from __future__ import annotations

import copy
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping

from .arena import PilotInvocationIdentity, SeatScopedPilotTools
from .carddb import CardDatabase
from .codex_exec_client import (
    CODEX_PILOT_PROVIDER,
    CODEX_PILOT_SEATS,
    CodexCliError,
    CodexExecClient,
    CodexPilotClient,
    CodexTurnResult,
    _optional_int,
)
from .codex_pilot_registry import FastPilotRegistry, FastPilotThread
from .record import refresh_record, utc_now, verify_record_suffix
from .session import CommanderSession
from .util import stable_json

__all__ = [
    "CODEX_PILOT_PROVIDER",
    "CODEX_PILOT_SEATS",
    "CodexCliArenaRunner",
    "CodexCliError",
    "CodexExecClient",
    "CodexPilotClient",
    "CodexTurnResult",
    "FastPilotRegistry",
    "FastPilotThread",
    "_optional_int",
    "refresh_record",
    "utc_now",
    "verify_record_suffix",
]


class CodexCliArenaRunner:
    """Neutral fixed-seat broker for four persistent fast Codex sessions."""

    REGISTRY_NAME = "codex-cli-pilots.json"
    BENCHMARK_NAME = "codex-cli-benchmark.json"

    def __init__(
        self,
        *,
        game_dir: str | Path,
        db_path: str | Path,
        client: CodexPilotClient,
        model: str = "gpt-5.6-sol",
        reasoning_effort: str = "low",
        service_tier: str = "priority",
        parent_session_id: str | None = None,
        response_schema: str | Path | None = None,
        bootstrap_timeout: float = 30,
        decision_timeout: float = 90,
        max_retries: int = 2,
    ):
        self.game_dir = Path(game_dir).resolve()
        self.db_path = Path(db_path).resolve()
        self.client = client
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.service_tier = service_tier
        self.parent_session_id = parent_session_id
        self.response_schema = (
            Path(response_schema).resolve()
            if response_schema is not None
            else (
                Path(__file__).parent
                / "schemas"
                / "codex-pilot-response.schema.json"
            ).resolve()
        )
        self.bootstrap_timeout = bootstrap_timeout
        self.decision_timeout = decision_timeout
        self.max_retries = max_retries
        self.registry: FastPilotRegistry | None = None

    @property
    def registry_path(self) -> Path:
        return self.game_dir / self.REGISTRY_NAME

    def _session(self) -> tuple[CardDatabase, CommanderSession]:
        db = CardDatabase(self.db_path)
        session = CommanderSession.load(
            db,
            self.game_dir,
            semantics_path=self.game_dir / "semantics.json",
        )
        return db, session

    def _verified_replay_baseline(
        self,
    ) -> tuple[dict[str, Any], int] | None:
        manifest = json.loads(
            (self.game_dir / "manifest.json").read_text(encoding="utf-8")
        )
        replay = dict(manifest.get("replay") or {})
        if replay.get("verification") != "pass":
            return None
        checkpoint = json.loads(
            (self.game_dir / "checkpoint.json").read_text(encoding="utf-8")
        )
        if checkpoint.get("state_hash") != manifest.get("final_state_hash"):
            return None
        db, session = self._session()
        try:
            command_count = len(session.commands)
            verified_commands = replay.get("verified_commands")
            if (
                verified_commands is not None
                and int(verified_commands) != command_count
            ):
                return None
            state = copy.deepcopy(session.state.to_dict(copy_journal_context=False))
            state["capabilities"] = {}
            return state, command_count
        finally:
            db.close()

    def _write_registry(self) -> None:
        if self.registry is None:
            raise CodexCliError("Fast-pilot registry is not initialized")
        temporary = self.registry_path.with_suffix(".json.tmp")
        temporary.write_text(
            stable_json(self.registry.to_dict()),
            encoding="utf-8",
        )
        temporary.replace(self.registry_path)

    def _load_registry(self) -> FastPilotRegistry | None:
        if not self.registry_path.exists():
            return None
        value = json.loads(self.registry_path.read_text(encoding="utf-8"))
        registry = FastPilotRegistry.from_dict(value)
        self._validate_registry_config(registry)
        return registry

    def _validate_registry_config(
        self,
        registry: FastPilotRegistry,
    ) -> None:
        expected = {
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "service_tier": self.service_tier,
        }
        for field, wanted in expected.items():
            actual = getattr(registry, field)
            if actual != wanted:
                raise CodexCliError(
                    f"Persistent pilot {field} changed from "
                    f"{actual!r} to {wanted!r}"
                )
        db, session = self._session()
        try:
            if registry.game_id != session.state.game_id:
                raise CodexCliError(
                    "Fast-pilot registry belongs to another game"
                )
        finally:
            db.close()

    @staticmethod
    def _bootstrap_prompt(seat: str) -> str:
        return (
            f"You are only the strategic pilot for seat {seat} in a "
            "four-player Commander game. You are persistent and seat-isolated, "
            "not the coordinator or rules arbiter. Never inspect another "
            "seat's private packet, memory, or hand. Never inspect checkpoint "
            "or analyst files. Never infer hidden information from filenames "
            "or deck order. Never act for another seat. Do not use tools, "
            "shell, files, network access, or subagents. Make adversarial "
            "high-quality decisions intended to win, follow realistic "
            "Commander mulligans, preserve concise strategic memory, reassess "
            "public threats, and use ordered plans for routine development. "
            "Stop a plan when state or stack changes materially. On later "
            "turns a trusted fixed-seat broker will provide only this seat's "
            "projected task/profile/memory. Return only the required JSON. "
            f"For this bootstrap return exactly "
            f'{{"status":"ready","seat":"{seat}"}}.'
        )

    def _new_registry(self, game_id: str) -> FastPilotRegistry:
        registry = FastPilotRegistry(
            game_id=game_id,
            model=self.model,
            reasoning_effort=self.reasoning_effort,
            service_tier=self.service_tier,
            parent_session_id=self.parent_session_id,
            provider_version=self.client.provider_version,
            provider_identity_verified=(
                self.client.provider_identity_verified
            ),
            model_identity_verified=self.client.model_identity_verified,
        )
        failures: list[str] = []
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(
                    self.client.start,
                    seat,
                    self._bootstrap_prompt(seat),
                    timeout=self.bootstrap_timeout,
                ): seat
                for seat in CODEX_PILOT_SEATS
            }
            for future in as_completed(futures):
                seat = futures[future]
                try:
                    result = future.result()
                    if result.tool_calls:
                        raise CodexCliError(
                            f"Seat {seat} used a bootstrap tool"
                        )
                    ready = json.loads(result.message)
                    if ready != {"status": "ready", "seat": seat}:
                        raise CodexCliError(
                            f"Seat {seat} returned an invalid bootstrap"
                        )
                    registry.threads[seat] = FastPilotThread(
                        seat=seat,
                        thread_id=result.thread_id,
                        thread_label=f"fast-pilot-{seat.lower()}",
                    )
                except Exception as exc:  # pragma: no cover - aggregation
                    failures.append(f"{seat}: {exc}")
        if failures:
            raise CodexCliError(
                "Could not start all four persistent pilots: "
                + "; ".join(sorted(failures))
            )
        registry.validate()
        return registry

    def _recover_seat_thread(
        self,
        seat: str,
        seat_rows: list[Mapping[str, Any]],
    ) -> FastPilotThread:
        if not seat_rows:
            raise CodexCliError(
                "Cannot replace a partially recorded persistent pilot pod"
            )
        handles = {
            str(row.get("thread_id"))
            for row in seat_rows
            if row.get("thread_id")
        }
        models = {
            str(row.get("model"))
            for row in seat_rows
            if row.get("model")
        }
        efforts = {
            str(row.get("reasoning_effort"))
            for row in seat_rows
            if row.get("reasoning_effort")
        }
        if len(handles) != 1 or models != {self.model} or efforts != {
            self.reasoning_effort
        }:
            raise CodexCliError(
                f"Seat {seat} has incompatible persistent identity history"
            )
        timestamps = sorted(
            str(row.get("invoked_at"))
            for row in seat_rows
            if row.get("invoked_at")
        )
        metrics = [dict(row.get("metrics") or {}) for row in seat_rows]
        return FastPilotThread(
            seat=seat,
            thread_id=next(iter(handles)),
            thread_label=str(
                seat_rows[0].get("thread_label")
                or f"fast-pilot-{seat.lower()}"
            ),
            profile_sent=True,
            invocation_count=len(seat_rows),
            first_invocation_at=timestamps[0] if timestamps else None,
            last_invocation_at=timestamps[-1] if timestamps else None,
            retries=sum(row.get("accepted") is False for row in seat_rows),
            input_tokens=sum(
                int(metric.get("input_tokens") or 0) for metric in metrics
            ),
            cached_input_tokens=sum(
                int(metric.get("cached_input_tokens") or 0)
                for metric in metrics
            ),
            output_tokens=sum(
                int(metric.get("output_tokens") or 0) for metric in metrics
            ),
            reasoning_output_tokens=sum(
                int(metric.get("reasoning_output_tokens") or 0)
                for metric in metrics
            ),
            latency_ms=sum(
                float(metric.get("latency_ms") or 0) for metric in metrics
            ),
        )

    def _recover_registry(
        self,
        session: CommanderSession,
    ) -> FastPilotRegistry | None:
        rows = [
            row
            for row in session.decisions
            if row.get("provider") == CODEX_PILOT_PROVIDER
            and row.get("provider_invoked") is True
        ]
        if not rows:
            return None
        threads = {
            seat: self._recover_seat_thread(
                seat,
                [
                    row
                    for row in rows
                    if row.get("principal") == f"pilot:{seat}"
                ],
            )
            for seat in CODEX_PILOT_SEATS
        }
        parents = {
            str(row.get("parent_session_id"))
            for row in rows
            if row.get("parent_session_id")
        }
        registry = FastPilotRegistry(
            game_id=session.state.game_id,
            model=self.model,
            reasoning_effort=self.reasoning_effort,
            service_tier=self.service_tier,
            parent_session_id=(
                self.parent_session_id
                or (next(iter(parents)) if len(parents) == 1 else None)
            ),
            provider_version=self.client.provider_version,
            provider_identity_verified=(
                self.client.provider_identity_verified
            ),
            model_identity_verified=self.client.model_identity_verified,
            threads=threads,
        )
        registry.validate()
        return registry

    def ensure_sessions(self) -> FastPilotRegistry:
        db, session = self._session()
        try:
            if session.state.config.semantic_policy != "trusted_only":
                raise CodexCliError(
                    "Codex operation arenas require semantic_policy=trusted_only"
                )
            if set(session.state.players) != set(CODEX_PILOT_SEATS):
                raise CodexCliError(
                    "Codex operation arenas require exactly seats A, B, C, D"
                )
            if not all(
                row.get("profile_fingerprint_match") is True
                for row in session.profile_validation.values()
            ):
                raise CodexCliError(
                    "Every seat requires an exact compatible profile fingerprint"
                )
            registry = self._load_registry()
            if registry is None:
                registry = self._recover_registry(session)
            if registry is None:
                registry = self._new_registry(session.state.game_id)
            self.registry = registry
            session.arena_metadata["parent_session_id"] = (
                registry.parent_session_id
            )
            session.arena_metadata["primary_made_strategic_decision"] = False
            session.arena_metadata["parent_made_strategic_decision"] = False
            session.arena_metadata["nested_pilot_subagents"] = False
            if session.record_status == "created":
                session.resume()
            session.save(self.game_dir)
        finally:
            db.close()
        self._write_registry()
        return self.registry

    @staticmethod
    def _decision_prompt(
        seat: str,
        task: Mapping[str, Any],
        *,
        profile: Mapping[str, Any] | None,
        memory: str,
        rejection: str | None = None,
    ) -> str:
        profile_block = (
            "\nEXACT_VALIDATED_PROFILE_JSON:\n" + stable_json(profile)
            if profile is not None
            else ""
        )
        retry_block = (
            "\nPRIOR_RESPONSE_REJECTION:\n" + str(rejection)[:500]
            if rejection
            else ""
        )
        return (
            f"Resolve exactly one current seat-{seat} Commander decision using "
            "only the seat-projected JSON below and your persistent strategic "
            "context. Do not use any tool, shell, file, network source, or "
            "subagent. Never mention or infer hidden information. Return one "
            "object conforming to the supplied schema. Select only an action_id "
            "present in legal_actions. For one action use action_id and an "
            "empty actions array. For an ordered plan use action_id null and "
            "the actions array. Each choices_json is a compact JSON object "
            'encoded as a string, normally "{}". Do not restate server-derived '
            "mana payments. Match every choice_schema exactly. A schema with "
            'field "decisions" and shape "object_map" requires choices_json '
            'like {"decisions":{"REF":"legal_value"}}. If its top_order '
            "contract applies, also include a top_order array containing "
            "exactly every ref mapped to top, in top-first order. "
            'A schema with field "search_cards" and shape "ref_array" '
            'requires {"search_cards":["REF"]}; use only ref strings from '
            "legal_refs, never the display objects, and put entry_pay_life "
            "beside search_cards when that boolean is offered. "
            "More generally, legal_refs always means raw ref strings: use one "
            "string for a singular field and an array of strings for plural "
            "fields such as cards, objects, targets, or search_cards. "
            "For a modal target_schema, choices_json must use "
            '{"modes":["MODE"],"targets":{"GROUP_ID":["REF"]}}. '
            "Use only group IDs and legal_refs inside the selected entry of "
            "mode_schemas; the top-level legal_refs is a union across modes "
            "and does not make a ref legal for every mode. Never use a "
            'singular "mode" field. On retry, rebuild choices_json from the '
            "current schema instead of preserving a rejected target or "
            "choice shape. "
            "Include a plan category, reason under 180 "
            "characters, confidence, yield (normally null), and bounded "
            "memory_update. Follow realistic Commander mulligans without "
            "chasing an ideal hand.\n"
            "SEAT_TASK_JSON:\n"
            + stable_json(task)
            + profile_block
            + "\nSEAT_MEMORY:\n"
            + memory[:500]
            + retry_block
        )

    @staticmethod
    def _decode_choices(value: Any) -> dict[str, Any]:
        try:
            decoded = json.loads(str(value))
        except json.JSONDecodeError as exc:
            raise CodexCliError("Pilot choices_json is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise CodexCliError("Pilot choices_json must encode an object")
        return decoded

    @classmethod
    def normalize_response(cls, message: str) -> dict[str, Any]:
        try:
            raw = json.loads(message)
        except json.JSONDecodeError as exc:
            raise CodexCliError("Pilot response is not JSON") from exc
        if not isinstance(raw, dict):
            raise CodexCliError("Pilot response must be a JSON object")
        action_id = raw.get("action_id")
        actions: list[dict[str, Any]] = []
        for item in list(raw.get("actions") or []):
            if not isinstance(item, Mapping) or not item.get("action_id"):
                raise CodexCliError(
                    "Every ordered action requires a server action_id"
                )
            choices = cls._decode_choices(item.get("choices_json", "{}"))
            action = {"action_id": str(item["action_id"])}
            if choices:
                action["choices"] = choices
            actions.append(action)
        if bool(action_id) == bool(actions):
            raise CodexCliError(
                "Pilot must return exactly one action_id or ordered actions"
            )
        response: dict[str, Any] = {}
        if action_id:
            response["action_id"] = str(action_id)
        else:
            response["actions"] = actions
        choices = cls._decode_choices(raw.get("choices_json", "{}"))
        if choices:
            response["choices"] = choices
        response.update(
            {
                "plan": str(raw.get("plan") or ""),
                "reason": str(raw.get("reason") or ""),
                "confidence": raw.get("confidence"),
                "yield": raw.get("yield"),
                "memory_update": str(raw.get("memory_update") or "")[:500],
            }
        )
        return response

    def _identity(
        self,
        thread: FastPilotThread,
        turn: CodexTurnResult,
    ) -> PilotInvocationIdentity:
        assert self.registry is not None
        return PilotInvocationIdentity(
            provider=CODEX_PILOT_PROVIDER,
            model=self.model,
            reasoning_effort=self.reasoning_effort,
            thread_id=thread.thread_id,
            thread_label=thread.thread_label,
            parent_session_id=self.registry.parent_session_id,
            provider_invoked=True,
            provider_identity_verified=(
                self.registry.provider_identity_verified
            ),
            model_identity_verified=self.registry.model_identity_verified,
            model_configured=self.model,
            reasoning_effort_configured=self.reasoning_effort,
            invocation_id=None,
            input_tokens=turn.input_tokens,
            cached_input_tokens=turn.cached_input_tokens,
            output_tokens=turn.output_tokens,
            reasoning_output_tokens=turn.reasoning_output_tokens,
            latency_ms=turn.latency_ms,
        )

    def _pause(self, kind: str, label: str) -> None:
        db, session = self._session()
        try:
            session.pause(
                {
                    "kind": kind[:100],
                    "label": label[:500],
                    "decision_id": (
                        session.state.pending_decision.decision_id
                        if session.state.pending_decision
                        else None
                    ),
                    "decision_kind": (
                        session.state.pending_decision.kind
                        if session.state.pending_decision
                        else None
                    ),
                }
            )
            session.arena_metadata["stop_reason"] = kind
            session.save(self.game_dir)
        finally:
            db.close()

    def _suppressed_meaningful_windows(self) -> int:
        db, session = self._session()
        try:
            return sum(
                int(
                    player.stats.get("decision_optimization", {}).get(
                        "suppressed_meaningful_windows", 0
                    )
                )
                for player in session.state.players.values()
            )
        finally:
            db.close()

    def _next_state(self) -> tuple[str | None, int, bool, str]:
        db, session = self._session()
        try:
            session.engine.pump()
            session.save(self.game_dir)
            pending = session.pending_principals()
            return (
                pending[0] if pending else None,
                session.state.turn_sequence,
                session.state.game_over,
                session.record_status,
            )
        finally:
            db.close()

    def _resolve_one(self, seat: str) -> int:
        if self.registry is None:
            raise CodexCliError("Fast-pilot registry is not initialized")
        thread = self.registry.threads[seat]
        task_tools = SeatScopedPilotTools.open(
            game_dir=self.game_dir,
            db_path=self.db_path,
            seat=seat,
        )
        try:
            task = task_tools.get_task()
            if task is None:
                return 0
            profile = (
                task_tools.get_profile() if not thread.profile_sent else None
            )
            memory = task_tools.get_memory()
        finally:
            task_tools.close()
        retry_task = task
        rejection: str | None = None
        invocations = 0
        for retry_index in range(self.max_retries + 1):
            prompt = self._decision_prompt(
                seat,
                retry_task,
                profile=profile if retry_index == 0 else None,
                memory=memory,
                rejection=rejection,
            )
            turn = self.client.resume(
                thread.thread_id,
                prompt,
                response_schema=self.response_schema,
                timeout=self.decision_timeout,
            )
            invocations += 1
            thread.record(turn, retry=retry_index > 0)
            thread.profile_sent = True
            self._write_registry()
            if turn.tool_calls:
                raise CodexCliError(
                    f"Seat {seat} used forbidden pilot tools: "
                    + ", ".join(turn.tool_calls)
                )
            response = self.normalize_response(turn.message)
            submit_tools = SeatScopedPilotTools.open(
                game_dir=self.game_dir,
                db_path=self.db_path,
                seat=seat,
                identity=self._identity(thread, turn),
            )
            try:
                result = submit_tools.submit_action(response)
                if result.get("accepted"):
                    if response.get("memory_update"):
                        submit_tools.update_memory(
                            str(response["memory_update"])
                        )
                    return invocations
                rejection = str(result.get("error") or "Action rejected")
                retry_value = result.get("retry")
                if not isinstance(retry_value, Mapping):
                    break
                retry_task = copy.deepcopy(dict(retry_value))
            finally:
                submit_tools.close()
        raise CodexCliError(
            f"Seat {seat} exhausted {self.max_retries + 1} responses "
            f"for one decision: {rejection or 'invalid response'}"
        )

    def _benchmark(self, *, stop_reason: str, invocations: int) -> None:
        assert self.registry is not None
        payload = {
            "schema_version": 1,
            "provider": CODEX_PILOT_PROVIDER,
            "provider_version": self.registry.provider_version,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "service_tier": self.service_tier,
            "provider_identity_verified": (
                self.registry.provider_identity_verified
            ),
            "model_identity_verified": self.registry.model_identity_verified,
            "pilot_invocations_this_run": invocations,
            "stop_reason": stop_reason,
            "threads": {
                seat: asdict(self.registry.threads[seat])
                for seat in CODEX_PILOT_SEATS
            },
            "notes": {
                "usage": (
                    "Token counts are recorded only from Codex turn.completed "
                    "events; unavailable values remain absent from decisions."
                ),
                "privacy": (
                    "The neutral broker relays one fixed-seat projection and "
                    "never writes packet contents to this benchmark."
                ),
            },
        }
        path = self.game_dir / self.BENCHMARK_NAME
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(stable_json(payload), encoding="utf-8")
        temporary.replace(path)

    def _check_next_step(
        self,
        *,
        through_turn: int,
    ) -> tuple[str | None, str | None]:
        if self._suppressed_meaningful_windows():
            self._pause(
                "suppressed_meaningful_window",
                "A meaningful decision window was suppressed; "
                "the fast arena stopped before another pilot call.",
            )
            return None, "suppressed_meaningful_window"
        principal, turn_sequence, game_over, record_status = self._next_state()
        if game_over:
            return None, "game_over"
        if record_status == "paused":
            return None, "record_paused"
        if through_turn > 0 and turn_sequence >= through_turn:
            return None, "turn_limit"
        if principal == "arbiter":
            self._pause(
                "material_semantic",
                "Trusted-only play requested live rules arbitration; "
                "the run stopped without improvisation.",
            )
            return None, "material_semantic"
        if not principal:
            self._pause(
                "infrastructure",
                "The engine produced no next principal before game end.",
            )
            return None, "no_next_principal"
        if not principal.startswith("pilot:"):
            self._pause(
                "infrastructure",
                f"Unsupported arena principal {principal!r}.",
            )
            return None, "unsupported_principal"
        seat = principal.split(":", 1)[1]
        if seat not in CODEX_PILOT_SEATS:
            self._pause(
                "seat_isolation",
                f"Unexpected pilot seat {seat!r}.",
            )
            return None, "seat_isolation"
        return seat, None

    def _run_decision_loop(
        self,
        *,
        through_turn: int,
        max_invocations: int,
    ) -> tuple[str, int]:
        invocations = 0
        try:
            while invocations < max_invocations:
                seat, stop_reason = self._check_next_step(
                    through_turn=through_turn
                )
                if stop_reason is not None or seat is None:
                    return stop_reason or "unknown", invocations
                used = self._resolve_one(seat)
                if used == 0:
                    continue
                invocations += used
        except CodexCliError as exc:
            self._pause("codex_transport", str(exc))
            self._benchmark(
                stop_reason="codex_transport",
                invocations=invocations,
            )
            raise
        return "invocation_limit", invocations

    def _verify_replay(
        self,
        *,
        replay_baseline: tuple[dict[str, Any], int] | None,
        invocations: int,
    ) -> dict[str, Any]:
        try:
            db = CardDatabase(self.db_path)
            try:
                if replay_baseline is not None:
                    baseline_state, baseline_commands = replay_baseline
                    return verify_record_suffix(
                        self.game_dir,
                        db,
                        baseline_state=baseline_state,
                        baseline_commands=baseline_commands,
                    )
                current = CommanderSession.load(
                    db,
                    self.game_dir,
                    semantics_path=self.game_dir / "semantics.json",
                )
                preserved_status = (
                    None if current.state.game_over else current.record_status
                )
                refreshed = refresh_record(
                    self.game_dir,
                    db,
                    status=preserved_status,
                    verify_replay=True,
                )
                return dict(refreshed.get("replay_result") or {})
            finally:
                db.close()
        except Exception as exc:
            self._pause(
                "command_replay",
                "Exact command replay failed; this run is not evidence: "
                + str(exc),
            )
            self._benchmark(
                stop_reason="command_replay",
                invocations=invocations,
            )
            raise CodexCliError(
                "Exact command replay failed; the arena was paused"
            ) from exc

    def _build_run_summary(
        self,
        *,
        stop_reason: str,
        invocations: int,
        replay_result: dict[str, Any] | None,
    ) -> dict[str, Any]:
        principal, turn_sequence, game_over, record_status = self._next_state()
        assert self.registry is not None
        return {
            "game_id": self.registry.game_id,
            "record": str(self.game_dir),
            "stop_reason": stop_reason,
            "turn_sequence": turn_sequence,
            "game_over": game_over,
            "record_status": record_status,
            "next_principal": principal,
            "pilot_invocations": invocations,
            "pilot_thread_count": 4,
            "persistent_thread_ids": {
                seat: self.registry.threads[seat].thread_id
                for seat in CODEX_PILOT_SEATS
            },
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "service_tier": self.service_tier,
            "provider_identity_verified": (
                self.registry.provider_identity_verified
            ),
            "model_identity_verified": self.registry.model_identity_verified,
            "suppressed_meaningful_windows": (
                self._suppressed_meaningful_windows()
            ),
            "replay": replay_result,
        }

    def run(
        self,
        *,
        through_turn: int = 8,
        max_invocations: int = 200,
        verify_replay: bool = True,
    ) -> dict[str, Any]:
        self.ensure_sessions()
        replay_baseline = self._verified_replay_baseline()
        stop_reason, invocations = self._run_decision_loop(
            through_turn=through_turn,
            max_invocations=max_invocations,
        )
        self._benchmark(stop_reason=stop_reason, invocations=invocations)
        replay_result = (
            self._verify_replay(
                replay_baseline=replay_baseline,
                invocations=invocations,
            )
            if verify_replay
            else None
        )
        return self._build_run_summary(
            stop_reason=stop_reason,
            invocations=invocations,
            replay_result=replay_result,
        )
