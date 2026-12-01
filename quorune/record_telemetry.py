"""Aggregate saved command and provider audit rows without rereading their prefix."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .sealed_journal import SealedJournal


@dataclass
class _Calls:
    attempted: int = 0
    accepted: int = 0
    rejected: int = 0
    retries: int = 0
    seen: set = field(default_factory=set)

    def add(self, row: Mapping[str, Any], key: object) -> None:
        self.attempted += 1
        self.accepted += bool(row.get("accepted"))
        self.rejected += row.get("accepted") is False
        if key in self.seen or int(row.get("retry_count") or 0) > 0:
            self.retries += 1
        self.seen.add(key)


_THREAD_VALUES = {
    "thread_label": "thread_label",
    "thread_handle": "thread_handle",
    "provider": "provider",
    "model_configured": "model_configured",
    "model_reported": "model",
    "reasoning_effort_configured": "reasoning_effort_configured",
    "reasoning_effort_reported": "reasoning_effort",
}


@dataclass
class _Thread:
    calls: _Calls = field(default_factory=_Calls)
    decisions: set[str] = field(default_factory=set)
    values: dict[str, set[str]] = field(default_factory=dict)
    first_call: str | None = None
    last_call: str | None = None
    provider_verified: bool = True
    model_verified: bool = True

    def add(self, row: Mapping[str, Any]) -> None:
        self.calls.add(row, str(row.get("decision_id") or ""))
        if row.get("decision_id"):
            self.decisions.add(str(row["decision_id"]))
        for output_key, source_key in _THREAD_VALUES.items():
            value = row.get(source_key)
            if output_key == "thread_handle" and not value:
                value = row.get("thread_id")
            if value:
                self.values.setdefault(output_key, set()).add(str(value))
        if row.get("invoked_at"):
            timestamp = str(row["invoked_at"])
            self.first_call = min(self.first_call or timestamp, timestamp)
            self.last_call = max(self.last_call or timestamp, timestamp)
        self.provider_verified &= bool(row.get("provider_identity_verified"))
        self.model_verified &= bool(row.get("model_identity_verified"))

    def render(self, seat: str, prior: Mapping[str, Any]) -> dict[str, Any]:
        values = {
            key: next(iter(self.values[key])) if len(self.values.get(key, ())) == 1 else None
            for key in _THREAD_VALUES
        }
        provider_recorded = values["provider"] is not None
        if values["thread_label"] is None:
            values["thread_label"] = prior.get("thread_label") or f"quorune-pilot-{seat.lower()}"
        if values["provider"] is None:
            values["provider"] = "unavailable"
        count = self.calls.attempted
        return {
            "seat": seat, **values,
            "provider_recorded": provider_recorded,
            "first_provider_call_at": self.first_call,
            "last_provider_call_at": self.last_call,
            "total_calls": count,
            "accepted_calls": self.calls.accepted,
            "rejected_calls": self.calls.rejected,
            "retry_calls": self.calls.retries,
            "decisions_served": len(self.decisions),
            "reused": len(self.decisions) > 1 or (not self.decisions and count > 1),
            "interruption_events": int(prior.get("interruption_events", 0)),
            "restart_events": int(prior.get("restart_events", 0)),
            "provider_identity_verified": bool(count) and self.provider_verified,
            "model_identity_verified": bool(count) and self.model_verified,
        }


@dataclass
class _Decisions:
    calls: _Calls = field(default_factory=_Calls)
    decisions: set[str] = field(default_factory=set)
    handles: set[str] = field(default_factory=set)
    threads: dict[str, _Thread] = field(default_factory=dict)
    rejected_attempts: dict[tuple[str | None, str], int] = field(default_factory=dict)
    arbiter_calls: int = 0
    ordered_plans: int = 0

    def add(self, row: Mapping[str, Any]) -> None:
        decision_id = row.get("decision_id")
        principal = row.get("principal")
        if decision_id:
            self.decisions.add(str(decision_id))
        if not row.get("accepted") and isinstance(principal, str) and (decision_id is None or isinstance(decision_id, str)):
            key = (decision_id, principal)
            self.rejected_attempts[key] = self.rejected_attempts.get(key, 0) + 1
        plan = row.get("plan")
        self.ordered_plans += bool(row.get("accepted")) and isinstance(plan, list) and len(plan) > 1
        if row.get("provider_invoked") is not True:
            return
        role = row.get("role")
        self.calls.add(row, (str(role or ""), str(principal or ""), str(row.get("decision_id") or "")))
        self.arbiter_calls += role == "arbiter"
        handle = row.get("thread_handle") or row.get("thread_id")
        if role == "pilot" and handle:
            self.handles.add(str(handle))
        if isinstance(principal, str) and principal.startswith("pilot:"):
            if principal not in self.threads:
                self.threads[principal] = _Thread()
            self.threads[principal].add(row)


def _prefix_identity(rows: Sequence[Mapping[str, Any]]) -> object | None:
    return rows.prefix_identity if type(rows) is SealedJournal and rows.shareable else None


class RecordTelemetry:
    """Reuse accumulated telemetry while the source journals retain their prefixes."""

    def __init__(self) -> None:
        self._decisions = _Decisions()
        self._decision_identity = self._command_identity = None
        self._decision_count = self._command_count = self._automatic = 0

    def _update_decisions(self, decisions: Sequence[Mapping[str, Any]]) -> None:
        decision_identity = _prefix_identity(decisions)
        if decision_identity is None or self._decision_identity is not decision_identity:
            self._decisions = _Decisions()
            self._decision_count = 0
        self._decision_identity = None
        for row in decisions[self._decision_count:]:
            self._decisions.add(row)
        self._decision_count = len(decisions)
        if decision_identity is not None:
            decisions.protect_verified_prefix(self._decision_count)
        self._decision_identity = decision_identity

    def update(self, decisions: Sequence[Mapping[str, Any]], commands: Sequence[Mapping[str, Any]]) -> None:
        self._update_decisions(decisions)
        command_identity = _prefix_identity(commands)
        if command_identity is None or self._command_identity is not command_identity:
            self._automatic = self._command_count = 0
        self._command_identity = None
        self._automatic += sum(row.get("execution") == "planned_automatic" for row in commands[self._command_count:])
        self._command_count = len(commands)
        if command_identity is not None:
            commands.protect_verified_prefix(self._command_count)
        self._command_identity = command_identity

    def rejected_attempts(
        self, decisions: Sequence[Mapping[str, Any]], decision_id: str | None, principal: str,
    ) -> int:
        self._update_decisions(decisions)
        return self._decisions.rejected_attempts.get((decision_id, principal), 0)

    def provider_metrics(self) -> dict[str, Any]:
        stats = self._decisions
        return {
            "game_decisions_created": len(stats.decisions),
            "provider_calls_attempted": stats.calls.attempted,
            "provider_calls_accepted": stats.calls.accepted,
            "provider_calls_rejected": stats.calls.rejected,
            "retry_provider_calls": stats.calls.retries,
            "accepted_commands": self._command_count,
            "automatic_decisions": self._automatic,
            "arbiter_calls_attempted": stats.arbiter_calls,
            "unique_pilot_threads": len(stats.handles),
            "persistent_threads_reused": None,
            "ordered_plans_submitted": stats.ordered_plans,
            "ordered_plan_actions_executed": self._automatic,
        }

    def thread(self, seat: str, prior: Mapping[str, Any]) -> dict[str, Any]:
        thread = self._decisions.threads.get(f"pilot:{seat}")
        return (thread if thread is not None else _Thread()).render(seat, prior)
