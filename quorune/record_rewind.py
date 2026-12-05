"""Restore a verified command prefix while preserving original rules and inputs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
import json
from pathlib import Path
from typing import Any

from .carddb import CardDatabase
from .engine import CommanderEngine
from .record import (
    ENGINE_VERSION,
    RECORD_SCHEMA_VERSION,
    _apply_replay_commands,
    _read_jsonl,
    _restore_replay_engine,
    database_fingerprint,
    event_from_record,
    read_initial_checkpoint,
    verify_record_integrity,
    semantics_fingerprint,
    verified_replay_inputs,
)
from .record_rewind_checkpoints import carry_rewind_checkpoints, newest_rewind_checkpoint
from .record_trust import VerifiedRecordRulesCache
from .rules.evidence import _capability_validation_snapshot
from .semantics import SemanticRegistry
from .session import CommanderSession, _state_projector


def rewind_boundaries(directory: Path, *, offset: int = 0, limit: int = 60) -> list[dict[str, Any]]:
    """Describe verified-route entry points without exposing private choice payloads."""
    commands = _read_jsonl(directory / "commands.jsonl")
    decisions = _read_jsonl(directory / "decisions.jsonl")
    accepted = {(row.get("decision_id"), row.get("after_state_hash")): row for row in decisions if row.get("accepted")}
    events = {row["id"]: row for row in _read_jsonl(directory / "events.jsonl") if "spectator" in row.get("visibility", ())}
    turns = {row["turn"]: row["active_player"] for row in events.values() if row["code"] == "turn.begin"}
    result = []
    previous_turn = None
    for index, command in enumerate(commands):
        row = accepted.get((command.get("decision_id"), command.get("after_state_hash")))
        if row is None:
            continue
        turn = int(row.get("turn") or 0)
        revision = 0 if index == 0 else (commands[index - 1].get("client_receipt") or {}).get("state_revision")
        if type(revision) is not int:
            continue
        resolves = []
        resolved_refs = []
        public_cast = ""
        for event_id in (command.get("client_receipt") or {}).get("event_ids", ()):
            event = events.get(event_id)
            if event and event["code"] == "stack.resolve":
                details = event.get("details") or {}
                if isinstance(ref := details.get("stack"), str):
                    resolved_refs.append(ref)
                resolves.append("Spell or ability")
            if event and event["code"] == "stack.cast" and event.get("actor") == row.get("seat"):
                stack_ref = (event.get("details") or {}).get("stack")
                if isinstance(stack_ref, str):
                    public_cast = event["summary"].partition(f" cast {stack_ref} ")[2].removesuffix(".")[:160]
        result.append({
            "command": index, "revision": revision, "turn": turn, "active_seat": turns.get(turn),
            "phase": row.get("phase"), "step": row.get("step"), "seat": row.get("seat"),
            "decision": row.get("kind"), "action": row.get("action"), "turn_start": turn != previous_turn,
            "resolved": resolves, "resolved_refs": resolved_refs,
            **({"public_cast": public_cast} if public_cast else {}),
        })
        previous_turn = turn
    return list(reversed(result))[offset:offset + limit]


def _restore_boundary(
    original: Path, database: CardDatabase, manifest: Mapping[str, Any], semantics: SemanticRegistry,
    commands: Sequence[Mapping[str, Any]], prefix: int,
) -> tuple[CommanderEngine, str]:
    cached = newest_rewind_checkpoint(original, commands, prefix, lambda: _read_jsonl(original / "opportunities.jsonl"))
    if cached is None:
        initial = read_initial_checkpoint(original / "initial-checkpoint.json.gz")
        command_index, state = 0, initial["state"]
        events = []
    else:
        command_index, state = cached
        events = [
            event_from_record(row) for row in _read_jsonl(original / "events.jsonl")
            if row["id"] <= state["event_sequence"]
        ]
    engine = _restore_replay_engine(database, state, semantics, manifest)
    if cached is not None:
        engine.state.events = events
        if command_index == prefix:
            return engine, commands[prefix]["before_state_hash"]
    _, state_hash = _apply_replay_commands(
        engine, commands[command_index:prefix], semantics, verify=True,
        capability_profile=str(manifest["format"]["review_profile"]),
        require_runtime_provenance=manifest.get("runtime_trust") is not None,
    )
    return engine, state_hash


@_capability_validation_snapshot()
def public_resolution_labels(
    original: Path, database: CardDatabase, target: dict[str, Any], *,
    rules_cache: VerifiedRecordRulesCache | None = None,
) -> list[str]:
    """Resolve display names through the historical spectator projection."""
    manifest, semantics = verified_replay_inputs(
        original, semantics_path=None, record_schema=RECORD_SCHEMA_VERSION,
        engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint, rules_cache=rules_cache,
    )
    commands = _read_jsonl(original / "commands.jsonl")
    prefix = int(target["command"])
    engine, state_hash = _restore_boundary(original, database, manifest, semantics, commands, prefix)
    if engine.state.revision != target["revision"] or state_hash != commands[prefix]["before_state_hash"]:
        raise ValueError("The selected resolution moved")
    labels = {item["id"]: item.get("label") for item in _state_projector(database, engine)._snapshot("spectator")["stack"]}
    return [str(labels.get(ref) or "Spell or ability")[:160] for ref in target["resolved_refs"]]


@_capability_validation_snapshot()
def prepare_rewind(
    original: Path, prepared: Path, database: CardDatabase, target: dict[str, Any], source_revision: int,
    *, rules_cache: VerifiedRecordRulesCache | None = None,
) -> list[str]:
    manifest = json.loads((original / "manifest.json").read_bytes())
    if (manifest["status"] != "paused" or manifest["replay"]["mode"] != "command_replay"
            or manifest["scryfall"]["metadata_hash"] != database_fingerprint(database)["metadata_hash"]):
        raise ValueError("The saved game cannot be rewound from this rules build")
    current = CommanderSession.load(database, original, verify_rules=True, rules_cache=rules_cache)
    if current.state.revision != source_revision:
        raise ValueError("The saved game changed after the rewind was proposed")
    commands = current.commands
    prefix = int(target["command"])
    if not 0 <= prefix < len(commands):
        raise ValueError("The rewind target is outside the verified record")
    engine, state_hash = _restore_boundary(original, database, manifest, current.engine.semantics, commands, prefix)
    if (engine.state.revision != target["revision"] or engine.state.turn_sequence != target["turn"]
            or engine.state.step != target["step"] or state_hash != commands[prefix]["before_state_hash"]):
        raise ValueError("The replay did not reach the proposed decision boundary")
    if prefix:
        anchor = commands[prefix - 1]
        accepted_index = next((index for index, row in enumerate(current.decisions)
                               if row.get("accepted") and row.get("decision_id") == anchor.get("decision_id")
                               and row.get("after_state_hash") == anchor.get("after_state_hash")), None)
        if accepted_index is None:
            raise ValueError("The replay decision journal is incomplete")
        decisions = current.decisions[:accepted_index + 1]
    else:
        decisions = []
    restored = replace(current, engine=engine, projector=_state_projector(database, engine), cursors={},
                       commands=commands[:prefix], decisions=decisions, plans={}, arena_metadata={})
    restored.pause({"kind": "administrative_stop", "label": "Match rewound by a unanimous vote"})
    restored.save(prepared, runtime_trust_snapshot=manifest.get("runtime_trust"))
    proof = verify_record_integrity(prepared, database, replay=False)
    persisted = json.loads((prepared / "manifest.json").read_bytes())
    if not proof["ok"] or persisted["final_state_hash"] != state_hash:
        raise ValueError("The rewound record failed exact verification")
    carry_rewind_checkpoints(original, prepared, commands[:prefix])
    return [row["client_command_id"] for row in commands[prefix:] if row.get("client_command_id")]
