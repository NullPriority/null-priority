from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping

from .codex_exec_client import (
    CODEX_PILOT_PROVIDER,
    CODEX_PILOT_SEATS,
    CodexCliError,
    CodexTurnResult,
)
from .record import utc_now


@dataclass(slots=True)
class FastPilotThread:
    seat: str
    thread_id: str
    thread_label: str
    profile_sent: bool = False
    invocation_count: int = 0
    first_invocation_at: str | None = None
    last_invocation_at: str | None = None
    retries: int = 0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    reasoning_output_tokens: int = 0
    latency_ms: float = 0.0

    def record(self, turn: CodexTurnResult, *, retry: bool) -> None:
        now = utc_now()
        self.invocation_count += 1
        self.first_invocation_at = self.first_invocation_at or now
        self.last_invocation_at = now
        self.retries += int(retry)
        self.input_tokens += int(turn.input_tokens or 0)
        self.cached_input_tokens += int(turn.cached_input_tokens or 0)
        self.output_tokens += int(turn.output_tokens or 0)
        self.reasoning_output_tokens += int(
            turn.reasoning_output_tokens or 0
        )
        self.latency_ms += turn.latency_ms


class FastPilotRegistry:
    SCHEMA_VERSION = 1

    def __init__(
        self,
        *,
        game_id: str,
        model: str,
        reasoning_effort: str,
        service_tier: str,
        parent_session_id: str | None,
        provider_version: str | None,
        provider_identity_verified: bool,
        model_identity_verified: bool,
        threads: Mapping[str, FastPilotThread] | None = None,
    ):
        self.game_id = game_id
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.service_tier = service_tier
        self.parent_session_id = parent_session_id
        self.provider_version = provider_version
        self.provider_identity_verified = provider_identity_verified
        self.model_identity_verified = model_identity_verified
        self.threads = dict(threads or {})

    def validate(self) -> None:
        if set(self.threads) != set(CODEX_PILOT_SEATS):
            raise CodexCliError(
                "The fast arena needs exactly four persistent seat sessions"
            )
        handles = [self.threads[seat].thread_id for seat in CODEX_PILOT_SEATS]
        if any(not handle for handle in handles) or len(set(handles)) != 4:
            raise CodexCliError(
                "Every seat needs a distinct nonempty Codex thread ID"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.SCHEMA_VERSION,
            "game_id": self.game_id,
            "provider": CODEX_PILOT_PROVIDER,
            "provider_version": self.provider_version,
            "provider_identity_verified": self.provider_identity_verified,
            "model": self.model,
            "model_identity_verified": self.model_identity_verified,
            "reasoning_effort": self.reasoning_effort,
            "service_tier": self.service_tier,
            "parent_session_id": self.parent_session_id,
            "nested_pilot_subagents": False,
            "threads": {
                seat: asdict(self.threads[seat])
                for seat in CODEX_PILOT_SEATS
                if seat in self.threads
            },
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FastPilotRegistry":
        if int(value.get("schema_version", 0)) != cls.SCHEMA_VERSION:
            raise CodexCliError("Unsupported fast-pilot registry version")
        threads = {
            str(seat): FastPilotThread(**dict(row))
            for seat, row in dict(value.get("threads") or {}).items()
        }
        registry = cls(
            game_id=str(value.get("game_id") or ""),
            model=str(value.get("model") or ""),
            reasoning_effort=str(value.get("reasoning_effort") or ""),
            service_tier=str(value.get("service_tier") or ""),
            parent_session_id=value.get("parent_session_id"),
            provider_version=value.get("provider_version"),
            provider_identity_verified=bool(
                value.get("provider_identity_verified")
            ),
            model_identity_verified=bool(
                value.get("model_identity_verified")
            ),
            threads=threads,
        )
        registry.validate()
        return registry
