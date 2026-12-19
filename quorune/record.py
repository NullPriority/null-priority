from __future__ import annotations

import copy
import gzip
import hashlib
import io
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .carddb import CardDatabase
from .characteristic_read_frames import pinned_oracle_program_reads
from .engine import CommanderEngine
from .model import Event, FinalizedEvent, GameState
from .native_rules import native as _native
from . import record_state_provenance
from .record_checkpoint import (
    CheckpointEncoding, VerifiedJournalWriter,
    RECORD_SCHEMA_VERSION,
    _atomic_checkpoint,
    _atomic_jsonl,
    _encode_record_checkpoint,
    authoritative_state_hash,
    capability_id,
    checkpoint_envelope,
    retain_rewind_checkpoint,
    checkpoint_state,
)
from .record_decks import deck_fingerprints, deck_list_fingerprints
from .record_privacy import hidden_information_audit
from .record_telemetry import RecordTelemetry
from .record_trust import (
    _canonical_hash,
    record_semantics_provenance,
    semantics_fingerprint,
    implicit_semantic_execution_provenance,
    rebase_command_semantics_provenance,
    runtime_trust_provenance,
    verified_replay_inputs,
    verified_replay_read_scope,
    validate_manifest_runtime_provenance,
    validate_programs_used_provenance,
    validate_resolution_provenance,
    validate_command_card_programs_used,
    submit_recorded_command,
)
from .sealed_journal import SealedJournalRow
from .semantics import SemanticRegistry
from .rules.capabilities import _json_decoder_policy
from .rules.evidence import _capability_validation_snapshot
from . import util
from .util import stable_json
from .version import __version__

ENGINE_VERSION = __version__
TRACE_LEVELS = {"minimal", "standard", "debug"}
RUN_STATES = {
    "created",
    "in_progress",
    "paused",
    "complete",
    "aborted",
    "corrupt",
}

_MANIFEST_BUILTIN_COPY = getattr(_native, "copy_characteristic_read", None)
_MANIFEST_DEEPCOPY = copy.deepcopy
_MANIFEST_DEEPCOPY_CODE = _MANIFEST_DEEPCOPY.__code__
_MANIFEST_COPY_DISPATCH = getattr(copy, "_deepcopy_dispatch", None)
_MANIFEST_COPY_HANDLERS = tuple(
    (kind, handler, getattr(handler, "__code__", None))
    for kind in (type(None), bool, int, float, str, bytes, dict, list, tuple)
    for handler in ((_MANIFEST_COPY_DISPATCH or {}).get(kind),)
)

_STANDARD_OMIT = {
    "decision.response",
    "priority.pass",
    "step.begin",
    "turn.cleanup",
    "mana.empty",
    "permanent.untap",
}
_MINIMAL_OMIT = _STANDARD_OMIT | {
    "card.draw",
    "card.draw.private",
    "draw.skip",
    "library.shuffle",
    "mana.produce",
    "mana.ability",
    "zone.move",
}


_STANDARD_ACTIVITY_SUMMARIES = frozenset({"turn.begin", "land.play", "stack.cast", "stack.activate",
                                          "stack.trigger", "stack.copy", "stack.resolve", "stack.counter"})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def database_fingerprint(card_db: CardDatabase) -> dict[str, Any]:
    metadata = card_db.metadata()
    stable_metadata = {
        key: metadata[key]
        for key in sorted(metadata)
        if key not in {"database_path"}
    }
    return {
        "algorithm": "sha256",
        "metadata_hash": _canonical_hash(stable_metadata),
        "metadata": stable_metadata,
    }


def event_for_trace(
    event: Event, trace_level: str, *, copy_values: bool = True,
) -> dict[str, Any] | None:
    if trace_level not in TRACE_LEVELS:
        raise ValueError(f"Unknown trace level {trace_level!r}")
    if trace_level == "standard" and event.code in _STANDARD_OMIT:
        return None
    if trace_level == "minimal":
        if event.code in _MINIMAL_OMIT or event.importance <= 0:
            return None
        if event.code in {"combat.attack", "combat.damage"} and not event.details:
            return None
    payload = {
        "id": event.event_id,
        "revision": event.revision,
        "turn": event.turn_sequence,
        "active_player": event.active_player,
        "phase": event.phase,
        "step": event.step,
        "actor": event.actor,
        "code": event.code,
        "details": copy.deepcopy(event.details) if copy_values else event.details,
        "visibility": list(event.visibility) if copy_values else event.visibility,
        "importance": event.importance,
        "changed_objects": list(event.changed_objects) if copy_values else event.changed_objects,
        "changed_players": list(event.changed_players) if copy_values else event.changed_players,
    }
    public_activity = (trace_level == "standard" and event.code in _STANDARD_ACTIVITY_SUMMARIES
                       and (not event.visibility or "spectator" in event.visibility))
    if trace_level == "debug" or not event.details or public_activity:
        payload["summary"] = event.summary
    return payload


def _event_for_record(event: Event, trace_level: str) -> dict[str, Any] | None:
    """Borrow payloads already sealed by the event journal."""
    row = event_for_trace(event, trace_level, copy_values=False)
    if row is not None and type(event) is FinalizedEvent:
        return SealedJournalRow(row)
    return row


def event_from_record(data: Mapping[str, Any]) -> Event:
    return Event(
        event_id=int(data["id"]),
        revision=int(data.get("revision", 0)),
        turn_sequence=int(data.get("turn", 0)),
        active_player=data.get("active_player"),
        phase=str(data.get("phase") or ""),
        step=str(data.get("step") or ""),
        actor=data.get("actor"),
        code=str(data["code"]),
        summary=str(data.get("summary") or data["code"]),
        details=copy.deepcopy(dict(data.get("details") or {})),
        visibility=list(data.get("visibility") or []),
        importance=int(data.get("importance", 1)),
        changed_objects=list(data.get("changed_objects") or []),
        changed_players=list(data.get("changed_players") or []),
    )


_PRIOR_MANIFEST_FIELDS = ("game_id", "created_at", "migrated_from", "final_state_hash")
_REPLAY_CARRY_FIELDS = (
    "scope", "verification_strategy", "verified_commands", "verified_from_command", "base_state_hash",
)
_PRIOR_REPLAY_FIELDS = ("engine_version", "semantics_fingerprint", "verification", *_REPLAY_CARRY_FIELDS)
_MANIFEST_JSON_MODULE = json
_MANIFEST_JSON_DECODER = json._default_decoder
_MANIFEST_STABLE_JSON = stable_json
_MANIFEST_STABLE_JSON_CODE = stable_json.__code__
_MANIFEST_CANONICAL_JSON = getattr(_native, "canonical_json", None)


def _manifest_read_policy():
    methods = (Path.open, Path.read_text, Path.read_bytes)
    return _json_decoder_policy(), tuple((method, getattr(method, "__code__", None)) for method in methods)


_STOCK_MANIFEST_READ_POLICY = _manifest_read_policy()


def _uses_stock_manifest_reader() -> bool:
    return (json is _MANIFEST_JSON_MODULE and json._default_decoder is _MANIFEST_JSON_DECODER
            and _manifest_read_policy() == _STOCK_MANIFEST_READ_POLICY)


def _prior_manifest_fields(manifest):
    if (type(manifest) is not dict or manifest.get("schema_version") != RECORD_SCHEMA_VERSION
            or type(manifest.get("game_id")) is not str or type(manifest.get("replay")) is not dict):
        return None
    fields = {key: manifest[key] for key in _PRIOR_MANIFEST_FIELDS if key in manifest}
    replay = manifest["replay"]
    replay_fields = {key: replay[key] for key in _PRIOR_REPLAY_FIELDS if key in replay}
    if any(type(value) not in (str, int, bool, type(None))
           for value in (*fields.values(), *replay_fields.values())):
        return None
    return {**fields, "replay": replay_fields}


def _decode_prior_manifest(path: Path, raw: bytes | None = None) -> dict[str, Any]:
    if raw is None:
        return json.loads(path.read_text(encoding="utf-8"))
    # Decode the very bytes that failed attestation, with the original
    # strict UTF-8 and universal newline behavior.
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8") as source:
        return json.loads(source.read())


@dataclass(slots=True)
class _PriorManifestSnapshot:
    _attested: tuple[Path, bytes, dict[str, Any]] | None = None

    def read(self, path: Path, game_id: str) -> dict[str, Any]:
        attested, self._attested = self._attested, None
        if (attested is None or attested[0] != path or attested[2]["game_id"] != game_id
                or not _uses_stock_manifest_reader()):
            return _decode_prior_manifest(path)
        raw = path.read_bytes()
        if hashlib.sha256(raw).digest() == attested[1]:
            return attested[2]
        return _decode_prior_manifest(path, raw)

    def remember(self, path: Path, text: str, fields: dict[str, Any]) -> None:
        if "\n" not in text and "\r" not in text:
            self._attested = (path, hashlib.sha256(text.encode("utf-8")).digest(), fields)


def _read_prior_record_manifest(
    path: Path, state: GameState, snapshot: _PriorManifestSnapshot | None,
) -> dict[str, Any] | None:
    if not path.exists():
        if snapshot is not None:
            snapshot._attested = None
        return None
    prior = snapshot.read(path, state.game_id) if snapshot is not None else _decode_prior_manifest(path)
    prior_game_id = prior.get("game_id")
    if prior_game_id and prior_game_id != state.game_id:
        raise ValueError(f"Record directory belongs to game {prior_game_id}, not {state.game_id}")
    return prior


def _atomic_json(path: Path, payload: Any, *, _prior_manifest: _PriorManifestSnapshot | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    fields = None
    text = None
    if (_prior_manifest is not None and _MANIFEST_CANONICAL_JSON is not None
            and _uses_stock_manifest_reader() and stable_json is _MANIFEST_STABLE_JSON
            and stable_json.__code__ is _MANIFEST_STABLE_JSON_CODE
            and util._native_canonical_enabled and util.native_rules.native is _native
            and getattr(_native, "canonical_json", None) is _MANIFEST_CANONICAL_JSON):
        fields = _prior_manifest_fields(payload)
        if fields is not None:
            text = _MANIFEST_CANONICAL_JSON(payload)
    temporary.write_text(stable_json(payload) if text is None else text, encoding="utf-8")
    temporary.replace(path)
    if _prior_manifest is not None and text is not None and fields is not None:
        _prior_manifest.remember(path, text, fields)


_STOCK_ATOMIC_JSON = _atomic_json
_STOCK_ATOMIC_JSON_CODE = _atomic_json.__code__


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def provider_telemetry(
    decisions: Sequence[Mapping[str, Any]],
    commands: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    telemetry = RecordTelemetry()
    telemetry.update(decisions, commands)
    return telemetry.provider_metrics()


def derive_codex_arena_metadata(
    decisions: Sequence[Mapping[str, Any]],
    commands: Sequence[Mapping[str, Any]],
    seats: Sequence[str],
    *,
    existing: Mapping[str, Any] | None = None,
    _telemetry: RecordTelemetry | None = None,
) -> dict[str, Any]:
    if _telemetry is None:
        _telemetry = RecordTelemetry()
        _telemetry.update(decisions, commands)
    prior = dict(existing or {})
    prior_threads = {}
    for row in prior.get("threads", []):
        prior_threads.setdefault(str(row.get("seat")), row)
    threads = [_telemetry.thread(seat, prior_threads.get(seat, {})) for seat in seats]
    active = [row for row in threads if row["total_calls"] > 0]
    all_independent = (
        len(active) == len(seats)
        and len(
            {
                row["thread_handle"]
                for row in active
                if row["thread_handle"]
            }
        )
        == len(seats)
    )
    codex_recorded = bool(active) and len(active) == len(seats) and all(
        row["provider"] == "codex_subagent" for row in active
    )
    persistent_reuse = bool(active) and all(
        row["reused"] for row in active
    )
    telemetry = _telemetry.provider_metrics()
    telemetry["persistent_threads_reused"] = persistent_reuse
    return {
        "parent_session_id": prior.get("parent_session_id"),
        "pilot_thread_count": len(active),
        "unique_pilot_threads": telemetry["unique_pilot_threads"],
        "persistent_thread_reuse": persistent_reuse,
        "persistent_threads_reused": persistent_reuse,
        "primary_made_strategic_decision": bool(
            prior.get(
                "primary_made_strategic_decision",
                prior.get("parent_made_strategic_decision", False),
            )
        ),
        "parent_made_strategic_decision": bool(
            prior.get(
                "parent_made_strategic_decision",
                prior.get("primary_made_strategic_decision", False),
            )
        ),
        "provider_recorded": bool(active)
        and all(row["provider_recorded"] for row in active),
        "provider_identity_verified": bool(active)
        and all(row["provider_identity_verified"] for row in active),
        "model_configured": sorted(
            {
                row["model_configured"]
                for row in active
                if row["model_configured"]
            }
        ),
        "model_reported": sorted(
            {
                row["model_reported"]
                for row in active
                if row["model_reported"]
            }
        ),
        "model_identity_verified": bool(active)
        and all(row["model_identity_verified"] for row in active),
        "reasoning_effort_configured": sorted(
            {
                row["reasoning_effort_configured"]
                for row in active
                if row["reasoning_effort_configured"]
            }
        ),
        "reasoning_effort_reported": sorted(
            {
                row["reasoning_effort_reported"]
                for row in active
                if row["reasoning_effort_reported"]
            }
        ),
        "seat_projection_verified": bool(
            prior.get("seat_projection_verified", True)
        ),
        "all_active_seats_independently_piloted": all_independent,
        "codex_subagent_run_recorded": codex_recorded,
        "codex_subagent_run": codex_recorded,
        "threads": threads,
        "nested_pilot_subagents": bool(
            prior.get("nested_pilot_subagents", False)
        ),
        "telemetry": telemetry,
        "stop_reason": prior.get("stop_reason"),
    }


def pause_reason_for_state(state: GameState) -> dict[str, Any] | None:
    decision = state.pending_decision
    if decision is None:
        semantic_pause = next(
            (
                annotation
                for annotation in reversed(state.annotations)
                if annotation.get("kind") == "semantic_unsupported"
                and annotation.get("active", True)
            ),
            None,
        )
        if semantic_pause is None:
            return None
        return {
            "kind": "semantic_unsupported",
            "label": semantic_pause.get("label"),
            "semantic_key": semantic_pause.get("semantic_key"),
            "trust_level": semantic_pause.get("trust_level"),
            "stack": semantic_pause.get("stack"),
            "event": semantic_pause.get("event"),
            "semantic_policy": semantic_pause.get(
                "semantic_policy"
            ),
        }
    actor = decision.actors[0] if decision.actors else None
    context = decision.payload_by_actor.get(actor, {}) if actor else {}
    label = context.get("label")
    if not label and state.stack:
        label = state.stack[-1].label
    return {
        "kind": (
            "arbiter_required"
            if decision.role == "arbiter"
            else "pilot_required"
        ),
        "decision_id": decision.decision_id,
        "decision_kind": decision.kind,
        "principal": (
            decision.role
            if decision.role != "pilot"
            else f"pilot:{actor}"
        ),
        "label": label,
    }


def write_initial_checkpoint(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(temporary, "wt", encoding="utf-8") as handle:
        handle.write(stable_json(payload))
    temporary.replace(path)


def read_initial_checkpoint(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def _detach_manifest_runtime_trust(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    value = dict(snapshot)
    deepcopy = copy.deepcopy
    dispatch = getattr(copy, "_deepcopy_dispatch", None)
    if (_MANIFEST_BUILTIN_COPY is not None and deepcopy is _MANIFEST_DEEPCOPY
            and deepcopy.__code__ is _MANIFEST_DEEPCOPY_CODE
            and type(dispatch) is dict and dispatch is _MANIFEST_COPY_DISPATCH and all(
                (handler := dispatch.get(kind)) is original and getattr(handler, "__code__", None) is code
                for kind, original, code in _MANIFEST_COPY_HANDLERS
            )):
        detached = _MANIFEST_BUILTIN_COPY(value, deepcopy_compatible=True)
        if detached is not None:
            return detached
    return deepcopy(value)


def build_manifest(
    *,
    state: GameState,
    card_db: CardDatabase,
    semantics: SemanticRegistry,
    created_at: str,
    updated_at: str,
    replay_mode: str,
    deck_provenance: Mapping[str, Mapping[str, Any]] | None = None,
    profile_validation: Mapping[str, Mapping[str, Any]] | None = None,
    codex_arena: Mapping[str, Any] | None = None,
    provider_metrics: Mapping[str, Any] | None = None,
    status: str | None = None,
    pause_reason: Mapping[str, Any] | None = None,
    migrated_from: str | None = None,
    _state_hash: str | None = None,
    saved_semantics: Mapping[str, Any] | None = None,
    saved_semantics_provenance: tuple[str, dict[str, dict[str, Any]]] | None = None,
    runtime_trust_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    effective_status = (
        "complete"
        if state.game_over
        else str(status or "in_progress")
    )
    if effective_status not in RUN_STATES:
        raise ValueError(f"Unknown record status {effective_status!r}")
    list_fingerprints = deck_list_fingerprints(state)
    provenance = dict(deck_provenance or {})
    validations = dict(profile_validation or {})
    match_values = [
        validations.get(f"pilot:{seat}", {}).get(
            "profile_fingerprint_match"
        )
        for seat in state.turn_order
    ]
    overall_profile_match: bool | str = (
        all(value is True for value in match_values)
        if any(value is not None for value in match_values)
        else "unavailable"
    )
    registry_hash, program_trust = (
        saved_semantics_provenance or record_semantics_provenance(semantics, saved_semantics)
    )
    program_fingerprints = {key: entry["fingerprint"] for key, entry in program_trust.items()}
    return {
        "schema_version": RECORD_SCHEMA_VERSION,
        "record_schema_version": RECORD_SCHEMA_VERSION,
        "record_type": "mtg-commander-game",
        "game_id": state.game_id,
        "engine_version": ENGINE_VERSION,
        "state_version": state.state_version,
        "protocol_version": 2,
        "format": {
            **record_state_provenance.format_configuration(state.config, len(state.turn_order)),
            **record_state_provenance.format_state_versions(state),
        },
        "player_count": len(state.turn_order),
        "turn_order": list(state.turn_order),
        "players": [
            {
                "seat": seat,
                "name": state.players[seat].name,
                "deck": state.deck_names.get(seat, ""),
                "deck_fingerprint": list_fingerprints[seat],
                "deck_list_fingerprint": list_fingerprints[seat],
                "deck_source_fingerprint": provenance.get(seat, {}).get(
                    "deck_source_fingerprint"
                ),
                "deck_source": provenance.get(seat, {}).get("source"),
                "profile_validation": validations.get(f"pilot:{seat}"),
            }
            for seat in state.turn_order
        ],
        "fingerprint_algorithm_version": 1,
        "profile_fingerprint_match": overall_profile_match,
        "seed": state.config.seed,
        "trace_level": state.config.trace_level,
        "semantics_fingerprint": registry_hash,
        "semantics_registry": {
            "schema_version": 1,
            "hash": registry_hash,
        },
        "card_programs": {
            "schema_version": 2,
            "fingerprints": program_fingerprints,
            "trust": program_trust,
        },
        "runtime_trust": (
            _detach_manifest_runtime_trust(runtime_trust_snapshot)
            if runtime_trust_snapshot is not None else runtime_trust_provenance()
        ),
        "scryfall": database_fingerprint(card_db),
        "created_at": created_at,
        "started_at": created_at,
        "updated_at": updated_at,
        "ended_at": (
            updated_at
            if effective_status in {"complete", "aborted"}
            else None
        ),
        "status": effective_status,
        **(
            {"pause_reason": copy.deepcopy(dict(pause_reason))}
            if effective_status == "paused" and pause_reason
            else {}
        ),
        **(
            {"abort_reason": copy.deepcopy(dict(pause_reason))}
            if effective_status == "aborted" and pause_reason
            else {}
        ),
        "winner": state.winner,
        "draw": state.draw,
        "final_state_hash": _state_hash if _state_hash is not None else authoritative_state_hash(state),
        "replay": {
            "mode": replay_mode,
            "verification": "not_run",
            "engine_version": ENGINE_VERSION,
            "semantics_fingerprint": registry_hash,
            "card_program_fingerprints": dict(program_fingerprints),
        },
        "review": {
            "classification": "unreviewed",
            "eligible": False,
        },
        **(
            {"codex_arena": copy.deepcopy(dict(codex_arena))}
            if codex_arena
            else {}
        ),
        **(
            {"provider_telemetry": copy.deepcopy(dict(provider_metrics))}
            if provider_metrics is not None
            else {}
        ),
        **({"migrated_from": migrated_from} if migrated_from else {}),
    }


_STOCK_BUILD_MANIFEST = build_manifest
_STOCK_BUILD_MANIFEST_CODE = build_manifest.__code__


def write_record_privacy_audit(directory: Path, decisions: Sequence[Mapping[str, Any]]) -> None:
    _atomic_json(directory / "hidden-information-audit.json", hidden_information_audit(decisions))


def write_record(
    directory: str | Path,
    *,
    state: GameState,
    card_db: CardDatabase,
    semantics: SemanticRegistry,
    initial_checkpoint: Mapping[str, Any],
    commands: Sequence[Mapping[str, Any]],
    decisions: Sequence[Mapping[str, Any]],
    created_at: str,
    replay_mode: str = "command_replay",
    deck_provenance: Mapping[str, Mapping[str, Any]] | None = None,
    profile_validation: Mapping[str, Mapping[str, Any]] | None = None,
    codex_arena: Mapping[str, Any] | None = None,
    status: str | None = None,
    pause_reason: Mapping[str, Any] | None = None,
    migrated_from: str | None = None,
    saved_semantics: Mapping[str, Any] | None = None,
    saved_semantics_provenance: tuple[str, dict[str, dict[str, Any]]] | None = None,
    runtime_trust_snapshot: Mapping[str, Any] | None = None,
    include_privacy_audit: bool = True,
    decision_writer: VerifiedJournalWriter | None = None,
    command_writer: VerifiedJournalWriter | None = None,
    event_writer: VerifiedJournalWriter | None = None,
    opportunity_writer: VerifiedJournalWriter | None = None,
    telemetry_cache: RecordTelemetry | None = None,
    _prior_manifest: _PriorManifestSnapshot | None = None,
    _checkpoint_encoding: CheckpointEncoding | None = None,
) -> dict[str, Any]:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / "manifest.json"
    prior_manifest = _read_prior_record_manifest(manifest_path, state, _prior_manifest)
    updated_at = utc_now()
    telemetry = telemetry_cache if telemetry_cache is not None else RecordTelemetry()
    telemetry.update(decisions, commands)
    derived_arena = derive_codex_arena_metadata(
        decisions,
        commands,
        state.turn_order,
        existing=codex_arena,
        _telemetry=telemetry,
    )
    if status == "paused" and pause_reason is not None:
        derived_arena["stop_reason"] = copy.deepcopy(pause_reason)
    metrics = dict(derived_arena["telemetry"])
    # The serialized writer owns the game until every component is committed.
    state_hash, checkpoint_parts = _encode_record_checkpoint(
        state, encoding=_checkpoint_encoding,
        externalize_opportunities=(
            opportunity_writer is not None and status in {"created", "in_progress"}
            and not state.game_over and len(state.action_opportunities) >= 128
        ),
    )
    manifest = build_manifest(
        state=state,
        card_db=card_db,
        semantics=semantics,
        created_at=created_at,
        updated_at=updated_at,
        replay_mode=replay_mode,
        deck_provenance=deck_provenance,
        profile_validation=profile_validation,
        codex_arena=derived_arena,
        provider_metrics=metrics,
        status=status,
        pause_reason=pause_reason,
        migrated_from=migrated_from,
        _state_hash=state_hash,
        saved_semantics=saved_semantics,
        saved_semantics_provenance=saved_semantics_provenance,
        runtime_trust_snapshot=runtime_trust_snapshot,
    )
    if prior_manifest:
        if not migrated_from and prior_manifest.get("migrated_from"):
            manifest["migrated_from"] = prior_manifest["migrated_from"]
        if prior_manifest.get("created_at"):
            manifest["created_at"] = prior_manifest["created_at"]
        prior_replay = prior_manifest.get("replay", {})
        if (
            prior_manifest.get("final_state_hash") == manifest["final_state_hash"]
            and prior_replay.get("engine_version") == manifest["engine_version"]
            and prior_replay.get("semantics_fingerprint") == manifest["semantics_fingerprint"]
        ):
            manifest["replay"]["verification"] = prior_replay.get("verification", "not_run")
            for field in _REPLAY_CARRY_FIELDS:
                if field in prior_replay:
                    manifest["replay"][field] = copy.deepcopy(
                        prior_replay[field]
                    )
    _atomic_checkpoint(directory / "checkpoint.json", checkpoint_parts)
    command_path = directory / "commands.jsonl"
    if command_writer is None:
        _atomic_jsonl(command_path, commands)
    else:
        command_writer.write(command_path, commands)
    def project_event(event: Event) -> dict[str, Any] | None:
        return _event_for_record(event, state.config.trace_level)

    event_rows = (row for event in state.events if (row := project_event(event)) is not None)
    event_path = directory / "events.jsonl"
    if manifest["status"] == "complete" and manifest["trace_level"] == "debug":
        manifest["events_sha256"] = _atomic_jsonl(event_path, event_rows, seal=True)
    elif event_writer is not None:
        event_writer.write_events(
            event_path, state.events, state.config.trace_level,
            project_event,
        )
    else:
        _atomic_jsonl(event_path, event_rows)
    decision_path = directory / "decisions.jsonl"
    if decision_writer is None:
        _atomic_jsonl(decision_path, decisions)
    else:
        decision_writer.write(decision_path, decisions)
    opportunity_path = directory / "opportunities.jsonl"
    if opportunity_writer is None:
        _atomic_jsonl(opportunity_path, state.action_opportunities)
    else:
        opportunity_writer.write(opportunity_path, state.action_opportunities)
    optimization_keys = (
        "priority_windows_considered",
        "pass_only_windows_skipped",
        "yield_covered_windows",
        "suppressed_empty_windows",
        "suppressed_meaningful_windows",
        "yields_invalidated_by_phase",
        "yields_invalidated_by_draw",
        "yields_invalidated_by_action_change",
        "yields_invalidated_by_stack",
        "yields_invalidated_by_public_change",
    )
    optimization = {
        key: sum(
            int(
                player.stats.get("decision_optimization", {}).get(key, 0)
            )
            for player in state.players.values()
        )
        for key in optimization_keys
    }
    _atomic_json(
        directory / "call-benchmark.json",
        {
            "schema_version": 1,
            "source": "durable_decision_and_command_journals",
            "provider_telemetry": metrics,
            "decision_optimization": optimization,
        },
    )
    if include_privacy_audit:
        write_record_privacy_audit(directory, decisions)
    initial_path = directory / "initial-checkpoint.json.gz"
    if not initial_path.exists():
        write_initial_checkpoint(initial_path, initial_checkpoint)
    # The manifest is the commit marker for this atomically replaced component
    # set, so write it after every journal and checkpoint.
    writer = _atomic_json
    if (_prior_manifest is not None and writer is _STOCK_ATOMIC_JSON
            and writer.__code__ is _STOCK_ATOMIC_JSON_CODE and build_manifest is _STOCK_BUILD_MANIFEST
            and build_manifest.__code__ is _STOCK_BUILD_MANIFEST_CODE):
        writer(manifest_path, manifest, _prior_manifest=_prior_manifest)
    else:
        writer(manifest_path, manifest)
    if replay_mode == "command_replay" and manifest["status"] in {"in_progress", "paused"}:
        retain_rewind_checkpoint(directory, state, state_hash, checkpoint_parts, commands, decisions)
    return manifest


def _read_record_checkpoint(directory: Path) -> dict[str, Any]:
    checkpoint = json.loads((directory / "checkpoint.json").read_text(encoding="utf-8"))
    if "opportunity_journal_rows" in checkpoint:
        count = checkpoint["opportunity_journal_rows"]
        payload = checkpoint["state"]
        if (type(count) is not int or count < 0 or not isinstance(payload, dict)
                or "action_opportunities" in payload):
            raise ValueError("Invalid checkpoint opportunity journal reference")
        rows = _read_jsonl(directory / "opportunities.jsonl")
        if len(rows) != count or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Checkpoint opportunity journal is incomplete or malformed")
        restored = {**payload, "action_opportunities": rows}
        if authoritative_state_hash(restored) != checkpoint.get("state_hash"):
            raise ValueError("Checkpoint state hash does not match its opportunity journal")
        return {**checkpoint, "state": restored}
    return checkpoint


def load_record_state(directory: str | Path) -> GameState:
    directory = Path(directory)
    checkpoint = _read_record_checkpoint(directory)
    state = GameState.from_dict(checkpoint["state"])
    state.events = [
        event_from_record(row)
        for row in _read_jsonl(directory / "events.jsonl")
    ]
    return state


@_capability_validation_snapshot()
def replay_record(
    directory: str | Path,
    card_db: CardDatabase,
    *,
    semantics_path: str | Path | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    directory = Path(directory)
    manifest, semantics = verified_replay_inputs(
        directory, semantics_path=semantics_path, record_schema=RECORD_SCHEMA_VERSION,
        engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint,
    )
    initial = read_initial_checkpoint(directory / "initial-checkpoint.json.gz")
    mode = str(manifest.get("replay", {}).get("mode") or "command_replay")
    if mode == "legacy_snapshot":
        record_state_provenance.validate_initial_configuration(manifest, initial["state"])
        actual = authoritative_state_hash(initial["state"])
        expected = str(manifest["final_state_hash"])
        ok = actual == expected
        if verify and not ok:
            raise ValueError(f"Legacy snapshot hash mismatch: expected {expected}, got {actual}")
        return {
            "ok": ok,
            "mode": mode,
            "commands": 0,
            "final_state_hash": actual,
            "expected_state_hash": expected,
        }

    engine = _restore_replay_engine(card_db, initial["state"], semantics, manifest)
    applied, actual = _apply_replay_commands(
        engine,
        _read_jsonl(directory / "commands.jsonl"),
        semantics,
        verify=verify,
        capability_profile=str(
            manifest.get("format", {}).get("review_profile")
            or "commander_review"
        ),
        require_runtime_provenance=manifest.get("runtime_trust") is not None,
    )
    expected = str(manifest["final_state_hash"])
    ok = actual == expected
    if verify and not ok:
        raise ValueError(
            f"Final state hash mismatch: expected {expected}, got {actual}"
        )
    return {
        "ok": ok,
        "mode": mode,
        "commands": applied,
        "final_state_hash": actual,
        "expected_state_hash": expected,
    }


def _restore_replay_engine(
    card_db: CardDatabase,
    initial_state: Mapping[str, Any],
    semantics: SemanticRegistry,
    manifest: Mapping[str, Any],
) -> CommanderEngine:
    return _prepare_replay_engine(card_db, GameState.from_dict(initial_state), semantics, manifest)


def _prepare_replay_engine(
    card_db: CardDatabase,
    decoded_checkpoint: GameState,
    semantics: SemanticRegistry,
    manifest: Mapping[str, Any],
) -> CommanderEngine:
    """Validate the newly decoded checkpoint before binding the replay engine."""
    record_state_provenance.validate_configuration(
        manifest, decoded_checkpoint.config, len(decoded_checkpoint.turn_order)
    )
    record_state_provenance.validate_state_versions(manifest, decoded_checkpoint)
    engine = CommanderEngine(card_db, decoded_checkpoint, semantics)
    engine.permissions.reissue_pending()
    return engine

@verified_replay_read_scope
def _apply_replay_commands(
    engine: CommanderEngine,
    commands: Sequence[Mapping[str, Any]],
    semantics: SemanticRegistry,
    *,
    verify: bool,
    capability_profile: str,
    require_runtime_provenance: bool,
    after_verified_command: Callable[[int], None] | None = None,
) -> tuple[int, str]:
    """Replay commands, optionally observing each verified state without mutating it."""
    if after_verified_command is not None and not verify:
        raise ValueError("Command observers require rules verification")
    # The verifier owns this engine and appends native events. Use the same
    # immutable journal prefixes as the live command path.
    engine.state.seal_journals()
    applied = 0
    state_hash = None
    current_registry = semantics_fingerprint(semantics)
    for command in commands:
        command_semantics = command.get("semantics", {})
        recorded_registry = (
            command_semantics.get("registry_hash")
            or command.get("semantics_fingerprint")
        )
        if verify and recorded_registry and recorded_registry != current_registry:
            raise ValueError(
                f"Semantic registry mismatch at command {command.get('sequence')}"
            )
        if verify:
            validate_command_card_programs_used(command_semantics, semantics, sequence=command.get('sequence'))
        if verify and not require_runtime_provenance:
            validate_programs_used_provenance(
                command_semantics.get("programs_used", []),
                semantics,
                profile=capability_profile,
                require_runtime_provenance=require_runtime_provenance,
                sequence=command.get("sequence"),
                implicit_provenance=lambda key: (
                    implicit_semantic_execution_provenance(engine, key, include_spell_copies=require_runtime_provenance)
                ),
            )
        if verify:
            # The replay engine is private to this sequence. Provenance checks
            # between submissions only read authoritative state.
            if state_hash is None:
                state_hash = authoritative_state_hash(engine.state)
            if state_hash != command.get("before_state_hash"):
                raise ValueError(
                    f"Replay diverged before command {command.get('sequence')}: "
                    f"expected {command.get('before_state_hash')}, got {state_hash}"
                )
        principal = str(command["principal"])
        independent = command.get("action") == "concede_self"
        capability = engine.permissions.capability_for(principal)
        if not independent and capability is None:
            raise ValueError(f"No replay capability for {principal} at command {command.get('sequence')}")
        before_events = engine.state.event_sequence
        before_event_count = len(engine.state.events)
        with pinned_oracle_program_reads(semantics, catalog=getattr(engine, "card_db", None)):
            if independent:
                from .session import submit_self_concession
                from .record_trust import capture_stack_resolution_inputs
                from .turn_priority_model import PRIORITY_WINDOW_HOLDS_FIELD
                from .shortcut_priority import SHORTCUT_PRIORITY_FIELD

                payload = command.get("payload")
                if (not isinstance(payload, dict) or command.get("normalized_payload") != payload
                        or command.get("execution") != "external_decision"
                        or command.get("actor") != principal.removeprefix("pilot:")
                        or command.get("decision_id") != payload.get("decision_id")
                        or PRIORITY_WINDOW_HOLDS_FIELD in command or SHORTCUT_PRIORITY_FIELD in command):
                    raise ValueError("Malformed self-concession record")
                result, resolution_inputs, _ = submit_self_concession(
                    engine, principal, payload, capture_stack_resolution_inputs(engine.state),
                )
            else:
                result, resolution_inputs = submit_recorded_command(engine, command, principal, capability.token)
            if not result.ok:
                raise ValueError(f"Replay command {command.get('sequence')} rejected: {result.summary}")
            if verify and require_runtime_provenance:
                validate_resolution_provenance(
                    command_semantics.get("programs_used", []), semantics, engine=engine,
                    events=engine.state.events[before_event_count:], before_event_sequence=before_events,
                    captured=resolution_inputs, profile=capability_profile, sequence=command.get("sequence"),
                )
        if verify:
            state_hash = authoritative_state_hash(engine.state)
            if state_hash != command.get("after_state_hash"):
                raise ValueError(
                    f"Replay diverged after command {command.get('sequence')}: "
                    f"expected {command.get('after_state_hash')}, got {state_hash}"
                )
        applied += 1
        if after_verified_command is not None:
            after_verified_command(applied)
    if state_hash is None:
        state_hash = authoritative_state_hash(engine.state)
    return applied, state_hash


@_capability_validation_snapshot()
def verify_record_suffix(
    directory: str | Path,
    card_db: CardDatabase,
    *,
    baseline_state: Mapping[str, Any],
    baseline_commands: int,
) -> dict[str, Any]:
    """Verify newly appended commands from an already verified checkpoint.

    The caller must capture ``baseline_state`` while the record manifest still
    reports a passing replay for exactly ``baseline_commands`` commands. The
    previous command's recorded after-hash anchors that checkpoint to the
    existing proof chain; every appended command is then checked normally.
    """

    from .review_artifacts import write_review_artifacts
    from .session import CommanderSession

    directory = Path(directory)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if int(manifest.get("schema_version", 0)) != RECORD_SCHEMA_VERSION:
        raise ValueError("Replay requires a Game Record v3 directory")
    semantics = SemanticRegistry(directory / "semantics.json")
    if manifest.get("engine_version") != ENGINE_VERSION:
        raise ValueError(
            f"Engine version mismatch: record={manifest.get('engine_version')} "
            f"runtime={ENGINE_VERSION}"
        )
    if manifest.get("semantics_fingerprint") != semantics_fingerprint(
        semantics
    ):
        raise ValueError("Semantic registry fingerprint does not match record")
    validate_manifest_runtime_provenance(manifest, semantics)

    commands = list(_read_jsonl(directory / "commands.jsonl"))
    if baseline_commands < 0 or baseline_commands > len(commands):
        raise ValueError("Verified replay baseline command count is invalid")
    state_payload = copy.deepcopy(dict(baseline_state))
    state_payload["capabilities"] = {}
    state = GameState.from_dict(state_payload)
    record_state_provenance.validate_state_versions(manifest, state)
    base_state_hash = authoritative_state_hash(state)
    if baseline_commands:
        recorded_base_hash = commands[baseline_commands - 1].get(
            "after_state_hash"
        )
    else:
        initial = read_initial_checkpoint(
            directory / "initial-checkpoint.json.gz"
        )
        recorded_base_hash = authoritative_state_hash(initial["state"])
    if base_state_hash != recorded_base_hash:
        raise ValueError(
            "Verified replay baseline does not match its command-prefix hash"
        )

    engine = CommanderEngine(card_db, state, semantics)
    engine.permissions.reissue_pending()
    suffix_commands = commands[baseline_commands:]
    applied, actual = _apply_replay_commands(
        engine,
        suffix_commands,
        semantics,
        verify=True,
        capability_profile=str(
            manifest.get("format", {}).get("review_profile")
            or "commander_review"
        ),
        require_runtime_provenance=manifest.get("runtime_trust") is not None,
    )
    expected = str(manifest["final_state_hash"])
    if actual != expected:
        raise ValueError(
            f"Final state hash mismatch: expected {expected}, got {actual}"
        )
    result = {
        "ok": True,
        "mode": "command_replay",
        "commands": len(commands),
        "suffix_commands": applied,
        "verified_from_command": baseline_commands,
        "verification_strategy": "verified_prefix_suffix",
        "base_state_hash": base_state_hash,
        "final_state_hash": actual,
        "expected_state_hash": expected,
    }

    manifest["replay"].update(
        {
            "verification": "pass",
            "scope": (
                "complete_game"
                if manifest.get("status") == "complete"
                else "accepted_command_prefix"
            ),
            "verification_strategy": "verified_prefix_suffix",
            "verified_commands": len(commands),
            "verified_from_command": baseline_commands,
            "base_state_hash": base_state_hash,
        }
    )
    _atomic_json(manifest_path, manifest)
    session = CommanderSession.load(
        card_db,
        directory,
        semantics_path=directory / "semantics.json",
    )
    write_review_artifacts(
        directory,
        session.engine,
        decisions=session.decisions,
        manifest=manifest,
    )
    return result


def _rebase_command_semantics(
    directory: Path,
    registry: SemanticRegistry,
    *,
    capability_profile: str,
) -> None:
    fingerprint = semantics_fingerprint(registry)
    rows = rebase_command_semantics_provenance(
        _read_jsonl(directory / "commands.jsonl"),
        registry,
        registry_fingerprint=fingerprint,
        capability_profile=capability_profile,
    )
    _atomic_jsonl(directory / "commands.jsonl", rows)


def refresh_record(
    directory: str | Path,
    card_db: CardDatabase,
    *,
    status: str | None = None,
    verify_replay: bool = False,
) -> dict[str, Any]:
    """Rebuild every derived field from durable journals and checkpoint state."""

    from .review_artifacts import write_review_artifacts
    from .session import CommanderSession

    directory = Path(directory)
    session = CommanderSession.load(
        card_db,
        directory,
        semantics_path=directory / "semantics.json",
    )
    if status is not None:
        if status not in RUN_STATES:
            raise ValueError(f"Unknown record status {status!r}")
        session.record_status = status
    if session.state.game_over:
        session.record_status = "complete"
        session.pause_reason = None
    elif (
        session.record_status == "paused"
        or status == "paused"
        or (status is None and session.state.pending_decision is not None)
    ):
        session.pause(
            session.pause_reason
            or pause_reason_for_state(session.state)
        )
    session.save(directory)
    replay_result: dict[str, Any] | None = None
    if verify_replay:
        current_registry = semantics_fingerprint(session.engine.semantics)
        registry_drift = False
        for command in _read_jsonl(directory / "commands.jsonl"):
            recorded_registry = (
                command.get("semantics", {}).get("registry_hash")
                or command.get("semantics_fingerprint")
            )
            if (
                recorded_registry
                and recorded_registry != current_registry
            ):
                registry_drift = True
                break
        if not registry_drift:
            replay_result = replay_record(
                directory,
                card_db,
                semantics_path=directory / "semantics.json",
                verify=True,
            )
        else:
            # A semantic-pack refresh may change the registry hash while
            # leaving an accepted command prefix behavior-identical. Rebase
            # only after a full unchecked prefix run reproduces the recorded
            # checkpoint hash.
            replay_result = replay_record(
                directory,
                card_db,
                semantics_path=directory / "semantics.json",
                verify=False,
            )
            if (
                not replay_result["ok"]
                and session.state.pending_decision is not None
                and session.state.pending_decision.role == "arbiter"
                and session.state.stack
            ):
                # Preserve the exact unresolved boundary of a paused older
                # record. A newly shipped built-in pack must not retroactively
                # turn the recorded arbiter checkpoint into a different
                # private choice.
                semantic_key = session.state.stack[-1].semantic_key
                program = session.engine.semantics.get(semantic_key)
                if (
                    program is not None
                    and program.provenance.get("authored_by")
                    == "generic-search-v1"
                ):
                    session.engine.semantics.remove(str(semantic_key))
                    session.save(directory)
                    replay_result = replay_record(
                        directory,
                        card_db,
                        semantics_path=directory / "semantics.json",
                        verify=False,
                    )
            if replay_result["ok"]:
                _rebase_command_semantics(
                    directory,
                    session.engine.semantics,
                    capability_profile=session.state.config.review_profile,
                )
                replay_result = replay_record(
                    directory,
                    card_db,
                    semantics_path=directory / "semantics.json",
                    verify=True,
                )
        manifest_path = directory / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["replay"]["verification"] = (
            "pass" if replay_result["ok"] else "fail"
        )
        manifest["replay"]["scope"] = (
            "accepted_command_prefix"
            if not session.state.game_over
            else "complete_game"
        )
        _atomic_json(manifest_path, manifest)
        write_review_artifacts(
            directory,
            session.engine,
            decisions=session.decisions,
            manifest=manifest,
        )
    manifest = json.loads(
        (directory / "manifest.json").read_text(encoding="utf-8")
    )
    return {
        "record": str(directory),
        "status": manifest.get("status"),
        "pause_reason": manifest.get("pause_reason"),
        "provider_telemetry": manifest.get("provider_telemetry"),
        "codex_arena": manifest.get("codex_arena"),
        "replay": manifest.get("replay"),
        "replay_result": replay_result,
    }


def finalize_record(
    directory: str | Path,
    card_db: CardDatabase,
) -> dict[str, Any]:
    directory = Path(directory)
    checkpoint = _read_record_checkpoint(directory)
    state = GameState.from_dict(checkpoint["state"])
    status = "complete" if state.game_over else "paused"
    return refresh_record(
        directory,
        card_db,
        status=status,
        verify_replay=True,
    )


def verify_record_integrity(
    directory: str | Path,
    card_db: CardDatabase,
    *,
    replay: bool = True,
) -> dict[str, Any]:
    directory = Path(directory)
    manifest = json.loads(
        (directory / "manifest.json").read_text(encoding="utf-8")
    )
    checkpoint = _read_record_checkpoint(directory)
    decisions = _read_jsonl(directory / "decisions.jsonl")
    commands = _read_jsonl(directory / "commands.jsonl")
    state = GameState.from_dict(checkpoint["state"])
    errors: list[str] = []
    checkpoint_hash = authoritative_state_hash(state)
    if checkpoint.get("state_hash") != checkpoint_hash:
        errors.append("checkpoint state_hash does not match checkpoint state")
    if manifest.get("final_state_hash") != checkpoint_hash:
        errors.append("manifest final_state_hash does not match checkpoint")
    expected_metrics = provider_telemetry(decisions, commands)
    expected_arena = derive_codex_arena_metadata(
        decisions,
        commands,
        state.turn_order,
        existing=manifest.get("codex_arena"),
    )
    expected_metrics["persistent_threads_reused"] = expected_arena[
        "persistent_threads_reused"
    ]
    if manifest.get("provider_telemetry") != expected_metrics:
        errors.append(
            "manifest provider_telemetry disagrees with durable journals"
        )
    actual_arena = dict(manifest.get("codex_arena") or {})
    for key in (
        "codex_subagent_run_recorded",
        "provider_identity_verified",
        "model_identity_verified",
        "unique_pilot_threads",
        "persistent_thread_reuse",
        "persistent_threads_reused",
        "all_active_seats_independently_piloted",
        "threads",
    ):
        if actual_arena.get(key) != expected_arena.get(key):
            errors.append(
                f"manifest codex_arena.{key} disagrees with durable journals"
            )
    if (
        actual_arena.get("persistent_thread_reuse") is True
        and any(
            row.get("reused") is False
            for row in actual_arena.get("threads", [])
            if int(row.get("total_calls", 0)) > 0
        )
    ):
        errors.append(
            "global persistent reuse contradicts a per-thread reused=false"
        )
    replay_result: dict[str, Any] | None = None
    if replay:
        try:
            replay_result = replay_record(
                directory,
                card_db,
                semantics_path=directory / "semantics.json",
                verify=True,
            )
            if not replay_result["ok"]:
                errors.append("accepted command prefix replay failed")
        except Exception as exc:
            errors.append(f"accepted command prefix replay failed: {exc}")
    if manifest.get("status") == "paused":
        expected_pause = pause_reason_for_state(state)
        actual_pause = manifest.get("pause_reason")
        inferred_kinds = {"pilot_required", "arbiter_required"}
        if (
            isinstance(actual_pause, Mapping)
            and actual_pause.get("kind") not in inferred_kinds
        ):
            if not actual_pause.get("kind") or not actual_pause.get("label"):
                errors.append(
                    "explicit paused manifest reason is incomplete"
                )
            if (
                actual_pause.get("decision_id")
                and state.pending_decision
                and actual_pause.get("decision_id")
                != state.pending_decision.decision_id
            ):
                errors.append(
                    "explicit paused manifest decision_id disagrees with checkpoint"
                )
            if actual_arena.get("stop_reason") != actual_pause:
                errors.append(
                    "codex_arena stop_reason disagrees with explicit pause_reason"
                )
        elif actual_pause != expected_pause:
            errors.append(
                "paused manifest pause_reason disagrees with checkpoint"
            )
    return {
        "ok": not errors,
        "record": str(directory),
        "status": manifest.get("status"),
        "errors": errors,
        "replay": replay_result,
        "expected_provider_telemetry": expected_metrics,
    }


def migrate_v2_game(
    game_json: str | Path,
    output: str | Path,
    card_db: CardDatabase,
    *,
    trace_level: str = "standard",
    semantics_path: str | Path | None = None,
) -> dict[str, Any]:
    game_json = Path(game_json)
    state = GameState.load(game_json)
    state.config.trace_level = trace_level
    state.config.profile = state.config.effective_profile(len(state.turn_order))
    semantics = SemanticRegistry(semantics_path)
    created_at = utc_now()
    # Older elimination code moved every owned card to the public ``outside``
    # zone and marked it known to every seat. That did not prove the hidden
    # hand or library had actually been revealed. Reconstruct only identities
    # supported by public event evidence and otherwise preserve the restrictive
    # knowledge state.
    public_refs: set[str] = set()
    public_codes = {
        "land.play",
        "stack.cast",
        "stack.activate",
        "combat.attack",
        "combat.block",
        "library.search",
        "cleanup.discard",
        "zone.move",
        "permanent.untap",
        "state.creatures_died",
    }
    for event in state.events:
        if event.code not in public_codes:
            continue
        details = event.details
        for key in ("object", "source", "card", "kept"):
            if details.get(key):
                public_refs.add(str(details[key]))
        for key in ("objects", "moved"):
            public_refs.update(str(value) for value in details.get(key) or [])
    restricted = 0
    for card in state.cards.values():
        if (
            card.owner in state.eliminated_players
            and card.zone == "outside"
            and card.ref not in public_refs
        ):
            card.known_to = [card.owner]
            card.revealed_to = []
            card.annotations["migration_hidden_zone_uncertain"] = True
            card.annotations["hidden_after_owner_left"] = True
            restricted += 1
    if restricted:
        state.annotations.append(
            {
                "kind": "migration_uncertainty",
                "scope": "eliminated-player hidden zones",
                "objects_restricted": restricted,
                "note": (
                    "V2 did not retain enough history to reconstruct exact "
                    "knowledge; identities were kept private unless public "
                    "event evidence supported disclosure."
                ),
            }
        )
    initial = checkpoint_envelope(state)
    output_path = Path(output)
    output_path.mkdir(parents=True, exist_ok=True)
    existing_manifest = output_path / "manifest.json"
    if existing_manifest.exists():
        existing_game = json.loads(existing_manifest.read_text(encoding="utf-8")).get("game_id")
        if existing_game and existing_game != state.game_id:
            raise ValueError(
                f"Migration output belongs to game {existing_game}, not {state.game_id}"
            )
    write_initial_checkpoint(output_path / "initial-checkpoint.json.gz", initial)
    decisions = []
    for event in state.events:
        if event.code != "decision.response":
            continue
        decisions.append(
            {
                "sequence": len(decisions) + 1,
                "decision_id": event.details.get("decision"),
                "kind": None,
                "role": "pilot" if event.actor in state.players else event.actor,
                "principal": (
                    f"pilot:{event.actor}" if event.actor in state.players else event.actor
                ),
                "actor": event.actor,
                "seat": event.actor if event.actor in state.players else None,
                "action": event.details.get("action"),
                "accepted": True,
                "legacy_incomplete": True,
                "legal_alternatives": "unavailable",
                "reason": "unavailable in v2 record",
                "plan": "unavailable in v2 record",
                "plan_category": None,
                "provider_invoked": None,
                "retry_count": 0,
                "phase": event.phase,
                "step": event.step,
                "projected_state_hash": None,
                "observation_revision": event.revision,
                "observation_base_hash": None,
                "turn": event.turn_sequence,
            }
        )
    manifest = write_record(
        output,
        state=state,
        card_db=card_db,
        semantics=semantics,
        initial_checkpoint=initial,
        commands=[],
        decisions=decisions,
        created_at=created_at,
        replay_mode="legacy_snapshot",
        migrated_from=str(game_json),
    )
    manifest["replay"]["verification"] = "snapshot_only"
    manifest["started_at"] = None
    manifest["ended_at"] = None
    manifest["migrated_at"] = created_at
    _atomic_json(output_path / "manifest.json", manifest)
    return manifest


def inspect_game(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if path.is_dir() and (path / "manifest.json").exists():
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        checkpoint = json.loads((path / "checkpoint.json").read_text(encoding="utf-8"))
        return {
            "record_version": int(manifest.get("schema_version", 0)),
            "kind": "game-record",
            "path": str(path),
            "game_id": manifest.get("game_id"),
            "status": manifest.get("status"),
            "profile": manifest.get("format", {}).get("profile"),
            "trace_level": manifest.get("trace_level"),
            "commands": len(_read_jsonl(path / "commands.jsonl")),
            "events": len(_read_jsonl(path / "events.jsonl")),
            "decisions": len(_read_jsonl(path / "decisions.jsonl")),
            "state_hash": checkpoint.get("state_hash"),
            "replay": manifest.get("replay"),
        }
    game_json = path / "game.json" if path.is_dir() else path
    state = GameState.load(game_json)
    counts = Counter(event.code for event in state.events)
    by_ref = {card.ref: card for card in state.cards.values()}
    spells: dict[str, list[str]] = {seat: [] for seat in state.turn_order}
    cleanup_discards = Counter()
    for event in state.events:
        if event.code == "stack.cast" and event.actor in spells:
            ref = str(event.details.get("object") or "")
            spells[event.actor].append(
                by_ref[ref].printed_name if ref in by_ref else ref
            )
        elif event.code == "cleanup.discard" and event.actor:
            cleanup_discards[event.actor] += len(event.details.get("objects") or [])
    return {
        "record_version": 2,
        "kind": "legacy-monolith",
        "path": str(game_json),
        "game_id": state.game_id,
        "status": "complete" if state.game_over else "in_progress",
        "profile": state.config.effective_profile(len(state.turn_order)),
        "bytes": game_json.stat().st_size,
        "events": len(state.events),
        "capabilities": len(state.capabilities),
        "event_breakdown": {
            "decisions": counts["decision.response"],
            "priority_passes": counts["priority.pass"],
            "step_boundaries": counts["step.begin"],
            "lands_played": counts["land.play"],
            "spells_cast": counts["stack.cast"],
            "abilities_activated": counts["stack.activate"],
        },
        "players": {
            seat: {
                "deck": state.deck_names.get(seat, ""),
                "turns_begun": state.players[seat].turns_begun,
                "spells_cast": spells[seat],
                "cleanup_discards": cleanup_discards[seat],
            }
            for seat in state.turn_order
        },
        "winner": state.winner,
        "eliminated_players": list(state.eliminated_players),
        "warning": "Legacy game.json has no replayable command payloads or complete decision audit.",
    }
