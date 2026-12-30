"""Private exact restart points for the native match writer.

The active record owns the committed index. A blob staged before the active
record commit is unreachable until the same writer publishes that index.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import Any, Iterable


_DIGEST = re.compile(r"[a-f0-9]{64}")
_TIMELINE = re.compile(r"[a-f0-9]{32}")
_SAFE_INTEGER = 2**53 - 1
_REWIND_PAGE_SIZE = 60


def _ordinal(value: int) -> bool:
    return type(value) is int and 0 <= value <= _SAFE_INTEGER


@dataclass(frozen=True, slots=True)
class NativeBoundary:
    """Backend-issued public boundary and its trusted checkpoint seal."""

    command: int
    revision: int
    turn: int
    active_seat: str
    phase: str
    step: str
    decision: str
    seat: str | None
    digest: str
    timeline: str | None = None
    turn_start: bool = False

    def __post_init__(self) -> None:
        if not all(map(_ordinal, (self.command, self.revision, self.turn))):
            raise ValueError("The native rewind boundary has an invalid ordinal")
        if not _DIGEST.fullmatch(self.digest):
            raise ValueError("The native rewind boundary has an invalid digest")
        if self.timeline is not None and not _TIMELINE.fullmatch(self.timeline):
            raise ValueError("The native rewind boundary has an invalid timeline")
        if self.active_seat not in "ABCD" or len(self.active_seat) != 1 or self.seat not in (None, *"ABCD"):
            raise ValueError("The native rewind boundary has an invalid seat")

    def public_row(self) -> dict[str, Any]:
        return {
            "command": self.command, "revision": self.revision, "turn": self.turn,
            "active_seat": self.active_seat, "phase": self.phase, "step": self.step,
            "decision": self.decision, "seat": self.seat, "action": "", "resolved": [], "turn_start": self.turn_start,
        }


def policy_wire_revision(timeline: str | None, revision: str) -> str:
    """Keep the existing v1 hex transport while disallowing prior timelines."""
    if timeline is not None and not _TIMELINE.fullmatch(timeline):
        raise ValueError("Invalid native timeline")
    if not _TIMELINE.fullmatch(revision) or revision[:16] != "0" * 16:
        raise ValueError("Invalid native scheduler revision")
    epoch = "0" * 16 if timeline is None else sha256(timeline.encode("ascii")).hexdigest()[:16]
    return epoch + revision[16:]


def scheduler_policy_revision(timeline: str | None, revision: str) -> str:
    if not _TIMELINE.fullmatch(revision):
        raise ValueError("Invalid native wire revision")
    scheduler = "0" * 16 + revision[16:]
    if policy_wire_revision(timeline, scheduler) != revision:
        raise ValueError("The native priority timeline changed")
    return scheduler


def atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("wb", dir=path.parent, delete=False) as temporary:
        scratch = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
        except BaseException:
            temporary.close()
            scratch.unlink(missing_ok=True)
            raise
    try:
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


class NativeCheckpointPrefix:
    """Content-addressed slots. Only the enclosing writer commits an index."""

    def __init__(self, record_directory: Path) -> None:
        self._directory = record_directory / "rewind-checkpoints"

    def _path(self, digest: str) -> Path:
        if not _DIGEST.fullmatch(digest):
            raise ValueError("Invalid native checkpoint digest")
        path = self._directory / (digest + ".json")
        if path.resolve() != path:
            raise ValueError("Native checkpoint location changed")
        return path

    def stage(self, record: bytes) -> str:
        digest = sha256(record).hexdigest()
        path = self._path(digest)
        if path.exists():
            if path.read_bytes() != record:
                raise ValueError("A native checkpoint slot changed")
        else:
            atomic_bytes(path, record)
        return digest

    def read(self, boundary: NativeBoundary) -> bytes:
        data = self._path(boundary.digest).read_bytes()
        if sha256(data).hexdigest() != boundary.digest:
            raise ValueError("The native checkpoint seal changed")
        return data

    def copy_prefix(self, target: NativeCheckpointPrefix, boundaries: Iterable[NativeBoundary]) -> None:
        for boundary in boundaries:
            target.stage(self.read(boundary))

    def prune(self, live: Iterable[NativeBoundary]) -> None:
        keep = {boundary.digest for boundary in live}
        for path in self._directory.glob("*.json"):
            if path.stem not in keep and _DIGEST.fullmatch(path.stem) and not path.is_symlink():
                path.unlink(missing_ok=True)


def read_prefix(raw: object) -> tuple[NativeBoundary, ...]:
    """Validate the trusted record index before listing or preparing a rewind."""
    if not isinstance(raw, list):
        raise ValueError("Invalid native checkpoint prefix")
    try:
        boundaries = tuple(NativeBoundary(**row) for row in raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid native checkpoint boundary") from exc
    if any(left.command >= right.command or left.revision >= right.revision
           for left, right in zip(boundaries, boundaries[1:])):
        raise ValueError("The native checkpoint prefix is out of order")
    return boundaries


def rewind_rows(prefix: tuple[NativeBoundary, ...], offset: int = 0, *, command: int | None = None) -> list[dict[str, Any]]:
    if command is not None:
        boundary = next((row for row in prefix if row.command == command), None)
        return [boundary.public_row()] if boundary is not None else []
    end = max(0, len(prefix) - offset)
    start = max(0, end - _REWIND_PAGE_SIZE)
    return [row.public_row() for row in reversed(prefix[start:end])]


def paired_checkpoint(
    raw: bytes, *, game_id: str, catalog: str, revision: int, timeline: str | None,
) -> dict[str, Any]:
    """Check the outer storage binding before opaque Game/policy restore."""
    saved = json.loads(raw)
    if (not isinstance(saved, dict) or saved.get("game_id") != game_id
            or saved.get("catalog") != catalog or saved.get("revision") != revision
            or saved.get("timeline") != timeline):
        raise ValueError("The native checkpoint belongs to a different history")
    if saved.get("local_ai") and not saved.get("policy_checkpoint"):
        raise ValueError("The native rewind boundary is missing its Local AI companion")
    return saved
