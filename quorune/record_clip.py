from __future__ import annotations

"""Reconstruct verified historical observation frames without exporting game state."""

from pathlib import Path
from typing import Any, Mapping

from .carddb import CardDatabase
from .characteristic_read_frames import characteristic_read_frame
from .record import (
    ENGINE_VERSION,
    RECORD_SCHEMA_VERSION,
    _apply_replay_commands,
    _read_jsonl,
    _restore_replay_engine,
    database_fingerprint,
    read_initial_checkpoint,
    semantics_fingerprint,
    verified_replay_inputs,
)
from .record_trust import VerifiedRecordRulesCache
from .rules.evidence import _capability_validation_snapshot
from .session import _state_projector


MAX_CLIP_COMMANDS = 12
MAX_REPLAY_PREFIX = 1_500
_PILOT_ZONES = ("hand", "known_hand", "known_top")
_PUBLIC_ZONES = ("bf", "gy", "ex", "cmd")
_CARD_FIELDS = ("n", "cid", "t", "p", "q", "fd", "tok")


def _clip_cards(rows: object) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    return [
        {field: card[field] for field in _CARD_FIELDS if field in card}
        for card in rows[:100] if isinstance(card, Mapping)
    ]


def _clip_frame(snapshot: Mapping[str, Any], *, command: int, private_seat: str | None) -> dict[str, Any]:
    players = {}
    for seat, player in snapshot["players"].items():
        row = {field: player[field] for field in ("life", "poison", "in", "hand_n", "lib_n")}
        zones = (*_PUBLIC_ZONES, *_PILOT_ZONES) if seat == private_seat else _PUBLIC_ZONES
        row.update({zone: _clip_cards(player[zone]) for zone in zones if zone in player})
        players[seat] = row
    return {
        "command": command,
        "turn": {key: snapshot["turn"][key] for key in ("seq", "active", "phase", "step") if key in snapshot["turn"]},
        "players": players,
        "stack": [{key: row[key] for key in ("kind", "ctl", "label") if key in row} for row in snapshot["stack"][:100]],
    }


@_capability_validation_snapshot()
def project_replay_clip(
    directory: Path,
    card_db: CardDatabase,
    *,
    private_seat: str | None,
    first_command: int,
    last_command: int,
    rules_cache: VerifiedRecordRulesCache | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Project each verified command boundary before advancing the replay."""

    if (type(first_command) is not int or type(last_command) is not int
            or not 0 <= first_command <= last_command <= MAX_REPLAY_PREFIX
            or last_command - first_command >= MAX_CLIP_COMMANDS):
        raise ValueError("Choose a bounded sequence of recorded commands")
    manifest, semantics = verified_replay_inputs(
        directory, semantics_path=None, record_schema=RECORD_SCHEMA_VERSION,
        engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint,
        rules_cache=rules_cache,
    )
    if manifest.get("status") != "complete" or manifest.get("replay", {}).get("mode") != "command_replay":
        raise ValueError("Replay clips require a completed command record")
    if database_fingerprint(card_db)["metadata_hash"] != manifest.get("scryfall", {}).get("metadata_hash"):
        raise ValueError("Replay clip requires the recorded card catalog")
    initial = read_initial_checkpoint(directory / "initial-checkpoint.json.gz")
    engine = _restore_replay_engine(card_db, initial["state"], semantics, manifest)
    if private_seat is not None and private_seat not in engine.state.turn_order:
        raise ValueError("The requested replay perspective does not belong to the game")
    commands = _read_jsonl(directory / "commands.jsonl")
    if last_command > len(commands):
        raise ValueError("Replay clip exceeds recorded commands")
    proof = {
        "verify": True,
        "capability_profile": str(manifest.get("format", {}).get("review_profile") or "commander_review"),
        "require_runtime_provenance": manifest.get("runtime_trust") is not None,
    }
    private_frames, share_frames = [], []

    def observe(command: int) -> None:
        if command < first_command:
            return
        projector = _state_projector(card_db, engine)
        with characteristic_read_frame(engine):
            shared = _clip_frame(projector._snapshot("spectator"), command=command, private_seat=None)
            share_frames.append(shared)
            if private_seat is None:
                private_frames.append(shared)
            else:
                authorized = _clip_frame(projector._snapshot("pilot:" + private_seat),
                                         command=command, private_seat=private_seat)
                private_frames.append({**shared, "players": {
                    **shared["players"], private_seat: authorized["players"][private_seat],
                }})

    if first_command == 0:
        observe(0)
    _apply_replay_commands(engine, commands[:last_command], semantics, after_verified_command=observe, **proof)
    return {"requester_frames": private_frames, "share_frames": share_frames}
