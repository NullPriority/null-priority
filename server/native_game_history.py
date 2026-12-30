"""Private exact restart points for the native match writer.

The active record owns the committed index. A blob staged before the active
record commit is unreachable until the same writer publishes that index.
"""

from __future__ import annotations

from base64 import b64decode
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import Any, Iterable

from .native_rewind_tape import AcceptedStep, NativeRewindTape, TapeHead


SAVE_NAME = "native-match.json"
_DIGEST = re.compile(r"[a-f0-9]{64}")
_TIMELINE = re.compile(r"[a-f0-9]{32}")
_SAFE_INTEGER = 2**53 - 1
_MAX_U64 = (1 << 64) - 1
_MAX_U32 = (1 << 32) - 1
_REWIND_PAGE_SIZE = 60
_UNSET: Any = object()


def _ordinal(value: object) -> bool:
    return type(value) is int and 0 <= value <= _SAFE_INTEGER


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant in native record: {token}")


def decode_json_object(data: bytes | str, error: str = "Invalid native JSON object") -> dict[str, Any]:
    """Decode strict finite RFC 8259 JSON and guarantee a mapping root."""
    try:
        payload = json.loads(data, parse_constant=_reject_json_constant)
    except (TypeError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError(error) from exc
    if not isinstance(payload, dict):
        raise ValueError(error)
    return payload


def validate_wire_index(value: object, width: int) -> int | None:
    """Parse canonical ASCII unsigned decimal wire indices within `width` bits."""
    if type(value) is not str or not value.isascii() or not value.isdecimal():
        return None
    if len(value) > (20 if width == 64 else 10):
        return None
    index = int(value)
    return index if value == str(index) and 0 <= index < (1 << width) else None


def resolve_save_file(directory: Path) -> Path:
    """Resolve the active match record without following changed directory or file paths."""
    if directory.resolve() != directory:
        raise ValueError("The native save path changed")
    save = directory / SAVE_NAME
    if save.resolve() != save:
        raise ValueError("The native save path changed")
    return save


def read_record(path: Path) -> dict[str, Any]:
    """Decode a persisted native JSON record and guarantee a mapping root."""
    return decode_json_object(path.read_bytes(), "Invalid native save record")


def read_tape_head(record: Mapping[str, Any]) -> TapeHead:
    """Parse an optional persisted TapeHead without leaking raw TypeErrors."""
    raw = record.get("tape_head")
    if raw is None:
        return TapeHead()
    if not isinstance(raw, dict):
        raise ValueError("Invalid native rewind tape head")
    try:
        return TapeHead(**raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid native rewind tape head") from exc


def verify_checkpoint_scope(
    record: Mapping[str, Any],
    *,
    game_id: str,
    catalog: str | None = None,
    revision: int | None = None,
    timeline: str | None = _UNSET,
    require_local_ai_companion: bool = False,
) -> None:
    """Verify outer storage binding before trusting or restoring opaque native bytes."""
    if record.get("game_id") != game_id:
        raise ValueError("The native checkpoint belongs to a different history")
    if catalog is not None and record.get("catalog") != catalog:
        raise ValueError("The native checkpoint belongs to a different history")
    if revision is not None and record.get("revision") != revision:
        raise ValueError("The native checkpoint belongs to a different history")
    if timeline is not _UNSET and record.get("timeline") != timeline:
        raise ValueError("The native checkpoint belongs to a different history")
    if require_local_ai_companion and record.get("local_ai"):
        companion = record.get("policy_checkpoint")
        if type(companion) is not str or not companion:
            raise ValueError("The native rewind boundary is missing its Local AI companion")


def decode_checkpoint_pair(
    record: Mapping[str, Any], *, require_companion: bool = False,
) -> tuple[bytes, bytes | None]:
    """Decode snapshot and optional policy companion with strict base64 validation."""
    raw_snapshot = record.get("snapshot")
    if not isinstance(raw_snapshot, str):
        raise ValueError("The native checkpoint snapshot is missing or invalid")
    try:
        snapshot = b64decode(raw_snapshot, validate=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("The native checkpoint snapshot is invalid") from exc
    if require_companion and record.get("local_ai") and "policy_checkpoint" not in record:
        raise ValueError("The native rewind boundary is missing its Local AI companion")
    if "policy_checkpoint" not in record:
        return snapshot, None
    raw_companion = record["policy_checkpoint"]
    if not isinstance(raw_companion, str):
        raise ValueError("The native checkpoint policy companion is invalid")
    try:
        companion = b64decode(raw_companion, validate=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("The native checkpoint policy companion is invalid") from exc
    return snapshot, companion


def validate_boundary_point(point: object) -> dict[str, Any]:
    """Ensure a tape step boundary dict carries well-typed public fields."""
    if not isinstance(point, dict):
        raise ValueError("Invalid native rewind boundary descriptor")
    for key in ("revision", "turn"):
        if not _ordinal(point.get(key)):
            raise ValueError("The native rewind boundary has an invalid ordinal")
    for key in ("phase", "step", "decision"):
        if type(point.get(key)) is not str:
            raise ValueError("The native rewind boundary has an invalid field")
    active = point.get("active_seat")
    seat = point.get("seat")
    if type(active) is not str or active not in "ABCD" or len(active) != 1:
        raise ValueError("The native rewind boundary has an invalid seat")
    if seat is not None and (type(seat) is not str or seat not in "ABCD" or len(seat) != 1):
        raise ValueError("The native rewind boundary has an invalid seat")
    if "decision_id" in point and point["decision_id"] is not None:
        decision_id = point["decision_id"]
        if not (_ordinal(decision_id) or (type(decision_id) is str and validate_wire_index(decision_id, 64) is not None)):
            raise ValueError("The native rewind boundary has an invalid decision identifier")
    if "timeline" in point and point["timeline"] is not None:
        timeline = point["timeline"]
        if type(timeline) is not str or not _TIMELINE.fullmatch(timeline):
            raise ValueError("The native rewind boundary has an invalid timeline")
    return point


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
        if type(self.digest) is not str or not _DIGEST.fullmatch(self.digest):
            raise ValueError("The native rewind boundary has an invalid digest")
        if self.timeline is not None and (type(self.timeline) is not str or not _TIMELINE.fullmatch(self.timeline)):
            raise ValueError("The native rewind boundary has an invalid timeline")
        if (type(self.active_seat) is not str or self.active_seat not in "ABCD" or len(self.active_seat) != 1
                or (self.seat is not None and (type(self.seat) is not str or self.seat not in "ABCD" or len(self.seat) != 1))):
            raise ValueError("The native rewind boundary has an invalid seat")
        if not all(type(value) is str for value in (self.phase, self.step, self.decision)):
            raise ValueError("The native rewind boundary has an invalid field")
        if type(self.turn_start) is not bool:
            raise ValueError("The native rewind boundary has an invalid turn flag")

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
        boundaries = tuple(
            NativeBoundary(**row) if isinstance(row, dict) else (_ for _ in ()).throw(ValueError("Invalid boundary row"))
            for row in raw
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid native checkpoint boundary") from exc
    if any(left.command >= right.command or left.revision >= right.revision
           for left, right in zip(boundaries, boundaries[1:])):
        raise ValueError("The native checkpoint prefix is out of order")
    return boundaries


def rewind_rows(prefix: tuple[NativeBoundary, ...], offset: int = 0, *, command: int | None = None) -> list[dict[str, Any]]:
    if not _ordinal(offset):
        raise ValueError("Invalid native rewind offset")
    if command is not None:
        if not _ordinal(command):
            raise ValueError("Invalid native rewind command")
        boundary = next((row for row in prefix if row.command == command), None)
        return [boundary.public_row()] if boundary is not None else []
    end = max(0, len(prefix) - offset)
    start = max(0, end - _REWIND_PAGE_SIZE)
    return [row.public_row() for row in reversed(prefix[start:end])]


def paired_checkpoint(
    raw: bytes, *, game_id: str, catalog: str, revision: int, timeline: str | None,
) -> dict[str, Any]:
    """Check the outer storage binding before opaque Game/policy restore."""
    saved = decode_json_object(raw, "The native checkpoint belongs to a different history")
    verify_checkpoint_scope(
        saved, game_id=game_id, catalog=catalog, revision=revision, timeline=timeline,
        require_local_ai_companion=True,
    )
    return saved


@dataclass(frozen=True, slots=True)
class HistorySource:
    directory: Path
    record: dict[str, Any]
    through: int | None
    steps: tuple[tuple[TapeHead, AcceptedStep], ...]



def checkpoint_hashes(snapshot: bytes, companion: bytes | None) -> tuple[str, str | None]:
    return sha256(snapshot).hexdigest(), sha256(companion).hexdigest() if companion is not None else None


class NativeHistoryIndex:
    """Read the verified private history under the existing match owner's serialization."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def sources(self, game_id: str, directory: Path, record: dict[str, Any]) -> Iterator[HistorySource]:
        if not isinstance(record, dict) or not isinstance(record.get("catalog"), str):
            raise ValueError("The native rewind archive belongs to a different match")
        catalog = record["catalog"]
        through = None
        visited: set[str] = set()
        while True:
            verify_checkpoint_scope(record, game_id=game_id, catalog=catalog)
            if not _ordinal(record.get("revision")):
                raise ValueError("The native rewind archive has an invalid revision")
            head = read_tape_head(record)
            tape = NativeRewindTape(directory, record.get("timeline"))
            position = TapeHead()
            steps: list[tuple[TapeHead, AcceptedStep]] = []
            for entry in tape.committed(head):
                step = AcceptedStep.decode(entry.receipt)
                if steps and steps[-1][1].revision != step.boundary["revision"]:
                    raise ValueError("The native rewind tape does not reach its next boundary")
                steps.append((position, step))
                position = TapeHead(entry.ordinal + 1, entry.end, entry.offset, entry.digest)
            if steps:
                last = steps[-1][1]
                snapshot, companion = decode_checkpoint_pair(record)
                hashes = checkpoint_hashes(snapshot, companion)
                if last.revision != record["revision"] or hashes != (last.snapshot, last.companion):
                    raise ValueError("The native rewind tape does not verify the current saved boundary")
            yield HistorySource(directory, record, through, tuple(steps))
            parent = record.get("history_parent")
            if parent is None:
                return
            if not isinstance(parent, dict):
                raise ValueError("Invalid native rewind ancestry")
            proposal = parent.get("archive")
            cutoff = parent.get("before_revision")
            expected_sha = parent.get("record_sha256")
            if (not isinstance(proposal, str) or not _TIMELINE.fullmatch(proposal) or proposal in visited
                    or not _ordinal(cutoff) or cutoff > record["revision"]
                    or not isinstance(expected_sha, str) or not _DIGEST.fullmatch(expected_sha)):
                raise ValueError("Invalid native rewind ancestry")
            visited.add(proposal)
            through = cutoff if through is None else min(through, cutoff)
            directory = self._root / ".rewinds" / game_id / proposal / "original"
            save = resolve_save_file(directory)
            prior = save.read_bytes()
            if sha256(prior).hexdigest() != expected_sha:
                raise ValueError("The native rewind ancestor bytes changed")
            record = decode_json_object(prior, "Invalid native rewind ancestry")
            if not _ordinal(record.get("revision")) or record["revision"] < cutoff:
                raise ValueError("Invalid native rewind ancestry")

    def candidates(self, game_id: str, directory: Path, record: dict[str, Any]) -> list[tuple[HistorySource, NativeBoundary, TapeHead | None]]:
        candidates: dict[int, tuple[HistorySource, NativeBoundary, TapeHead | None]] = {}
        for source in self.sources(game_id, directory, record):
            old = read_prefix(source.record.get("history", []))
            for row in old:
                if source.through is None or row.revision < source.through:
                    candidates.setdefault(row.revision, (source, row, None))
            previous_turn = old[-1].turn if old else None
            for position, step in source.steps:
                point = validate_boundary_point(step.boundary)
                if ("timeline" in point and point["timeline"] is not None
                        and point["timeline"] != source.record.get("timeline")):
                    raise ValueError("The native rewind boundary has a different timeline")
                if not step.advances or point.get("decision_id") is None:
                    continue
                revision = point["revision"]
                if source.through is not None and revision >= source.through:
                    continue
                turn_start = previous_turn != point["turn"] if previous_turn is not None else revision == 0
                previous_turn = point["turn"]
                row = NativeBoundary(revision, revision, point["turn"], point["active_seat"], point["phase"], point["step"],
                                     point["decision"], point["seat"], position.tail_digest, source.record.get("timeline"), turn_start)
                candidates.setdefault(revision, (source, row, position))
        return [candidates[key] for key in sorted(candidates)]
