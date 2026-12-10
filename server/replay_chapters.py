from __future__ import annotations

"""Replay chapter ranges from recorded, visible command boundaries."""

from collections import OrderedDict
from collections.abc import Iterable, Mapping
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from itertools import islice
import json
from os import fstat
from pathlib import Path
from threading import Lock
from typing import Any

from quorune.permissions import is_public_visibility
from quorune.record_clip import MAX_CLIP_COMMANDS, MAX_REPLAY_PREFIX

from .community_games import verify_saved_game_build


_STACK_OPEN = {
    "stack.cast": "Spell",
    "stack.activate": "Activated ability",
    "stack.trigger": "Triggered ability",
    "stack.copy": "Stack copy",
}
_STACK_CLOSE = frozenset({"stack.resolve", "stack.counter", "stack.trigger.removed"})
_SEATS = frozenset("ABCD")
_JOURNAL_CACHE_LIMIT = 8 * 1024 * 1024
_PUBLIC_CHAPTERS = OrderedDict()
_PUBLIC_CHAPTERS_LOCK = Lock()


def _rows(path: Path, data: bytes | None = None) -> Iterable[dict[str, Any]]:
    source = path.open(encoding="utf-8") if data is None else TextIOWrapper(BytesIO(data), encoding="utf-8")
    with source:
        for line in source:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("A replay command or event is malformed")
            yield row


def _command_events(directory: Path, data: bytes | None = None) -> tuple[dict[int, int], int]:
    events = {}
    last_command = 0
    for last_command, command in enumerate(
        islice(_rows(directory / "commands.jsonl", data), MAX_REPLAY_PREFIX), start=1,
    ):
        receipt = command.get("client_receipt")
        event_ids = receipt.get("event_ids") if isinstance(receipt, Mapping) else None
        if isinstance(event_ids, list):
            for event_id in event_ids:
                if type(event_id) is int:
                    events.setdefault(event_id, last_command)
    return events, last_command


def _public_events(directory: Path, events: Mapping[int, int], seats: set[str], data: bytes | None = None) -> Iterable[tuple[int, dict[str, Any]]]:
    if not events:
        return
    last_event = max(events)
    for row in _rows(directory / "events.jsonl", data):
        event_id = row.get("id")
        visible = row.get("visibility")
        if type(event_id) is not int:
            continue
        if event_id > last_event:
            break
        if event_id not in events or not isinstance(visible, list) or not all(isinstance(scope, str) for scope in visible):
            continue
        if is_public_visibility(visible, seats):
            yield events[event_id], row


def _chapter(identity: str, label: str, kind: str, first: int, last: int) -> dict[str, Any]:
    return {
        "id": identity, "label": label, "kind": kind,
        "first_command": first, "last_command": max(first, min(last, first + MAX_CLIP_COMMANDS - 1)),
    }


def _public_chapters(
    events: Iterable[tuple[int, dict[str, Any]]], last_command: int, seats: set[str],
) -> list[dict[str, Any]]:
    chapters = []
    turn_starts = []
    stack_starts: dict[str, tuple[int, int, str]] = {}
    for command, event in events:
        code = event.get("code")
        actor = event.get("active_player")
        turn = event.get("turn")
        if code == "turn.begin" and type(turn) is int and isinstance(actor, str) and actor in seats:
            label = f"Turn {turn} · Seat {actor}"
            turn_starts.append((command, event["id"], label))
        details = event.get("details")
        if not isinstance(details, Mapping) or not isinstance(code, str):
            continue
        ref = details.get("copy_stack" if code == "stack.copy" else "stack")
        if not isinstance(ref, str):
            continue
        if code in _STACK_OPEN:
            stack_starts.setdefault(ref, (command, event["id"], _STACK_OPEN[code]))
        elif code in _STACK_CLOSE and (opened := stack_starts.pop(ref, None)) is not None:
            first, event_id, action = opened
            chapters.append(_chapter(f"stack-{event_id}", f"{action} · command {first}", "stack", first, command))

    for index, (first, event_id, label) in enumerate(turn_starts):
        last = turn_starts[index + 1][0] - 1 if index + 1 < len(turn_starts) else last_command
        chapters.append(_chapter(f"turn-{event_id}", label, "turn", first, last))
    return chapters


def _bounded_journal(path: Path) -> bytes | None:
    with path.open("rb") as source:
        if fstat(source.fileno()).st_size > _JOURNAL_CACHE_LIMIT:
            return None
        data = source.read(_JOURNAL_CACHE_LIMIT + 1)
    return data if len(data) <= _JOURNAL_CACHE_LIMIT else None


def _read_public_chapters(directory: Path, seats: set[str]) -> tuple[list[dict[str, Any]], int]:
    commands = _bounded_journal(directory / "commands.jsonl")
    # With no accepted command events the streaming reader need not open the
    # event journal. Keep that behavior for older records with no event file.
    events_bytes = None
    if commands is not None:
        try:
            events_bytes = _bounded_journal(directory / "events.jsonl")
        except OSError:
            pass

    key = None
    if commands is not None and events_bytes is not None:
        key = (sha256(commands).digest(), sha256(events_bytes).digest(), frozenset(seats))
        with _PUBLIC_CHAPTERS_LOCK:
            if key in _PUBLIC_CHAPTERS:
                _PUBLIC_CHAPTERS.move_to_end(key)
                chapters, last = _PUBLIC_CHAPTERS[key]
                return [dict(chapter) for chapter in chapters], last

    event_ids, last = _command_events(directory, commands)
    chapters = _public_chapters(_public_events(directory, event_ids, seats, events_bytes), last, seats)
    if key is not None:
        with _PUBLIC_CHAPTERS_LOCK:
            _PUBLIC_CHAPTERS[key] = (tuple(dict(chapter) for chapter in chapters), last)
            _PUBLIC_CHAPTERS.move_to_end(key)
            if len(_PUBLIC_CHAPTERS) > 16:
                _PUBLIC_CHAPTERS.popitem(last=False)
    return chapters, last


def replay_chapters(directory: Path, game_id: str, bookmarks: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    verify_saved_game_build(manifest)
    replay = manifest.get("replay")
    if (manifest.get("game_id") != game_id or manifest.get("status") != "complete"
            or not isinstance(replay, dict) or replay.get("mode") != "command_replay"):
        raise ValueError("Chapters require a completed command record")
    seats = manifest.get("turn_order")
    if (not isinstance(seats, list) or not 2 <= len(seats) <= 4
            or not all(isinstance(seat, str) and seat in _SEATS for seat in seats) or len(set(seats)) != len(seats)):
        raise ValueError("The replay seat order is invalid")

    chapters, last = _read_public_chapters(directory, set(seats))
    for row in bookmarks:
        command = row.get("command_count")
        label = row.get("label")
        identity = row.get("id")
        if (row.get("game_id") == game_id and type(command) is int and 0 <= command <= last
                and isinstance(label, str) and isinstance(identity, str)):
            chapters.append(_chapter("bookmark-" + identity, label, "bookmark", command, min(command + 1, last)))
    return sorted(chapters, key=lambda chapter: (chapter["first_command"], chapter["kind"], chapter["id"]))
