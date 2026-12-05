"""Private historical snapshots anchored to the committed command journal."""

from __future__ import annotations

import gzip
import json
import logging
import os
from pathlib import Path
import re
from shutil import copyfile
from typing import Any, Callable, Mapping, Sequence

from .model import GameState
from .record_checkpoint import RECORD_SCHEMA_VERSION, authoritative_state_hash

_DIRECTORY = "rewind-checkpoints"
_INTERVAL = 12
_RECENT_TURNS = 3
_HASH = re.compile(r"[0-9a-f]{64}")
_LOG = logging.getLogger(__name__)


def _checkpoint_path(directory: Path, command: Mapping[str, Any]) -> Path | None:
    revision = (command.get("client_receipt") or {}).get("state_revision")
    digest = command.get("after_state_hash")
    if type(revision) is not int or revision < 1 or not isinstance(digest, str) or not _HASH.fullmatch(digest):
        return None
    return directory / _DIRECTORY / f"{revision}-{digest}.json.gz"


def _link_snapshot(source: Path, destination: Path) -> None:
    if destination.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, destination)
    except OSError:
        temporary = destination.with_suffix(".tmp")
        copyfile(source, temporary)
        temporary.replace(destination)


def _prune_recent_turns(directory: Path, current_turn: int) -> None:
    for turn in directory.iterdir():
        if not turn.name.isdecimal() or int(turn.name) >= current_turn - _RECENT_TURNS + 1:
            continue
        if not turn.is_dir() or turn.is_symlink() or turn.resolve().parent != directory.resolve():
            continue
        for checkpoint in turn.glob("*.json"):
            checkpoint.unlink()
        turn.rmdir()


def retain_rewind_checkpoint(
    directory: Path, state: GameState, state_hash: str, parts: Sequence[bytes],
    commands: Sequence[Mapping[str, Any]], decisions: Sequence[Mapping[str, Any]],
) -> None:
    """Keep the already written snapshots for recent actions and earlier checkpoints."""
    if not commands or not decisions or commands[-1].get("after_state_hash") != state_hash:
        return
    path = _checkpoint_path(directory, commands[-1])
    if path is None:
        return
    last = decisions[-1]
    turn_started = last.get("turn") != state.turn_sequence
    changed_step = turn_started or (last.get("phase"), last.get("step")) != (state.phase, state.step)
    recent = path.parent / "recent"
    try:
        _link_snapshot(
            directory / "checkpoint.json",
            recent / str(state.turn_sequence) / path.with_suffix("").name,
        )
        if turn_started:
            _prune_recent_turns(recent, state.turn_sequence)
        if (changed_step or state.revision % _INTERVAL == 0) and not path.exists():
            temporary = path.with_suffix(".tmp")
            with gzip.open(temporary, "wb", compresslevel=1) as stream:
                stream.writelines(parts)
            temporary.replace(path)
    except OSError:
        _LOG.warning("Could not retain a historical rewind checkpoint", exc_info=True)


def _recent_snapshots(directory: Path) -> dict[str, Path]:
    recent = directory / _DIRECTORY / "recent"
    return {path.name: path for path in recent.glob("*/*.json")}


def newest_rewind_checkpoint(
    directory: Path, commands: Sequence[Mapping[str, Any]], target_index: int,
    load_opportunities: Callable[[], Sequence[Mapping[str, Any]]],
) -> tuple[int, dict[str, Any]] | None:
    """Read the nearest checkpoint whose state matches both adjacent commands."""
    if not (directory / _DIRECTORY).is_dir():
        return None
    opportunities = None
    recent = _recent_snapshots(directory)
    for command_index in range(target_index, 0, -1):
        anchor = commands[command_index - 1]
        path = _checkpoint_path(directory, anchor)
        digest = anchor.get("after_state_hash")
        if path is None or digest != commands[command_index].get("before_state_hash"):
            continue
        snapshot = recent.get(path.with_suffix("").name, path)
        if not snapshot.is_file():
            continue
        try:
            if snapshot.suffix == ".gz":
                with gzip.open(snapshot, "rt", encoding="utf-8") as stream:
                    checkpoint = json.load(stream)
            else:
                checkpoint = json.loads(snapshot.read_bytes())
            state = checkpoint["state"]
            if checkpoint["schema_version"] != RECORD_SCHEMA_VERSION or checkpoint["state_hash"] != digest:
                continue
            if state["revision"] != anchor["client_receipt"]["state_revision"]:
                continue
            if "opportunity_journal_rows" in checkpoint:
                count = checkpoint["opportunity_journal_rows"]
                if opportunities is None:
                    opportunities = load_opportunities()
                if type(count) is not int or not 0 <= count <= len(opportunities) or "action_opportunities" in state:
                    continue
                state["action_opportunities"] = list(opportunities[:count])
            if authoritative_state_hash(state) == digest:
                return command_index, state
        except (OSError, EOFError, KeyError, TypeError, ValueError):
            _LOG.warning("Ignoring an unreadable historical rewind checkpoint", exc_info=True)
    return None


def carry_rewind_checkpoints(
    source: Path, destination: Path, retained_commands: Sequence[Mapping[str, Any]],
) -> None:
    """Preserve only immutable snapshots still on the retained timeline."""
    if not (source / _DIRECTORY).is_dir():
        return
    recent = _recent_snapshots(source)
    for command in retained_commands:
        path = _checkpoint_path(source, command)
        if path is None:
            continue
        hot = recent.get(path.with_suffix("").name)
        try:
            if path.is_file():
                _link_snapshot(path, destination / _DIRECTORY / path.name)
            if hot is not None:
                _link_snapshot(hot, destination / hot.relative_to(source))
        except OSError:
            _LOG.warning("Could not carry a historical rewind checkpoint forward", exc_info=True)
