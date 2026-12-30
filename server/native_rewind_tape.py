"""Private append-only storage for opaque authoritative native replay receipts.

Only the active match writer stages data. The active checkpoint publishes the
new head atomically alongside its native snapshot and paired policy companion.
"""

from __future__ import annotations

from base64 import b64decode, b64encode
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from typing import Any, BinaryIO, Iterator


_SEMANTIC_DIGEST = re.compile(r"[a-f0-9]{64}")
_TIMELINE_ID = re.compile(r"[a-f0-9]{32}")
_EMPTY_DIGEST = "0" * 64


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Invalid JSON constant in native rewind tape: {value}")


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key in native rewind tape record")
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class TapeHead:
    rows: int = 0
    extent: int = 0
    tail_offset: int = 0
    tail_digest: str = _EMPTY_DIGEST

    def __post_init__(self) -> None:
        if any(type(value) is not int for value in (self.rows, self.extent, self.tail_offset)):
            raise ValueError("Invalid native rewind tape ordinal")
        if self.rows == 0 and (self.extent or self.tail_offset or self.tail_digest != _EMPTY_DIGEST):
            raise ValueError("Invalid empty native rewind tape")
        if (self.rows < 0 or self.extent < 0 or min(self.extent, self.tail_offset) < 0
                or self.rows == 1 and self.tail_offset != 0
                or self.rows > 0 and self.tail_offset >= self.extent
                or not isinstance(self.tail_digest, str)
                or not _SEMANTIC_DIGEST.fullmatch(self.tail_digest)):
            raise ValueError("Invalid native rewind tape head")


@dataclass(frozen=True, slots=True)
class TapeEntry:
    ordinal: int
    offset: int
    end: int
    digest: str
    receipt: bytes


@dataclass(frozen=True, slots=True)
class AcceptedStep:
    boundary: dict[str, Any]
    revision: int
    snapshot: str
    companion: str | None
    issued: bytes
    client_receipt: tuple[str, str, dict[str, Any]] | None = None

    def encode(self) -> bytes:
        return json.dumps({"boundary": self.boundary, "revision": self.revision, "snapshot": self.snapshot,
                           "companion": self.companion, "issued": b64encode(self.issued).decode("ascii"),
                           "client_receipt": self.client_receipt},
                          ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()

    @classmethod
    def decode(cls, data: bytes) -> AcceptedStep:
        row = json.loads(data, parse_constant=_reject_json_constant, object_pairs_hook=_strict_object)
        if not isinstance(row, dict) or set(row) != {"boundary", "revision", "snapshot", "companion", "issued", "client_receipt"}:
            raise ValueError("Invalid native accepted tape entry")
        boundary, revision = row["boundary"], row["revision"]
        if (not isinstance(boundary, dict) or type(boundary.get("revision")) is not int
                or boundary["revision"] < 0 or type(revision) is not int or revision < 0
                or revision - boundary["revision"] not in (0, 1)
                or not isinstance(row["snapshot"], str) or not _SEMANTIC_DIGEST.fullmatch(row["snapshot"])
                or row["companion"] is not None and (
                    not isinstance(row["companion"], str) or not _SEMANTIC_DIGEST.fullmatch(row["companion"]))):
            raise ValueError("The native tape entry has a different checkpoint scope")
        if not isinstance(row["issued"], str):
            raise ValueError("Missing accepted native response")
        issued = b64decode(row["issued"], validate=True)
        if not issued:
            raise ValueError("Missing accepted native response")
        client_receipt = row["client_receipt"]
        if client_receipt is not None:
            if not isinstance(client_receipt, (list, tuple)) or len(client_receipt) != 3:
                raise ValueError("Invalid native response receipt")
            key, digest, receipt = client_receipt
            if not isinstance(key, str) or not isinstance(digest, str) or not isinstance(receipt, dict):
                raise ValueError("Invalid native response receipt")
            client_receipt = (key, digest, receipt)
        return cls(boundary, revision, row["snapshot"], row["companion"], issued, client_receipt)

    @property
    def advances(self) -> bool:
        return self.revision > self.boundary["revision"]


class NativeRewindTape:
    """Protect the persisted append boundary without parsing native Game state."""

    def __init__(self, directory: Path, timeline: str | None) -> None:
        if timeline is not None and (not isinstance(timeline, str) or not _TIMELINE_ID.fullmatch(timeline)):
            raise ValueError("Invalid native rewind tape timeline")
        path = directory / "rewind-tape.jsonl"
        if path.resolve() != path:
            raise ValueError("Native rewind tape location changed")
        self._path = path
        self.timeline = timeline

    def checkpoint_path(self, head: TapeHead) -> Path:
        path = self._path.parent / "tape-checkpoints" / f"{head.rows}-{head.tail_digest}.json"
        if path.resolve() != path:
            raise ValueError("Native rewind checkpoint location changed")
        return path

    def _entry(self, stream: BinaryIO, head: TapeHead, expected_ordinal: int, predecessor: str | None) -> TapeEntry:
        offset = stream.tell()
        raw = stream.readline(head.extent - offset)
        if not raw.endswith(b"\n"):
            raise ValueError("Incomplete committed native rewind receipt")
        try:
            value = json.loads(raw, parse_constant=_reject_json_constant, object_pairs_hook=_strict_object)
        except json.JSONDecodeError as exc:
            raise ValueError("The committed native rewind tape head changed") from exc
        if (not isinstance(value, dict) or set(value) != {"version", "timeline", "ordinal", "previous", "receipt"}
                or type(value["version"]) is not int or value["version"] != 1 or value["timeline"] != self.timeline
                or type(value["ordinal"]) is not int or value["ordinal"] != expected_ordinal
                or not isinstance(value["previous"], str) or not _SEMANTIC_DIGEST.fullmatch(value["previous"])
                or expected_ordinal == 0 and value["previous"] != _EMPTY_DIGEST
                or predecessor is not None and value["previous"] != predecessor
                or not isinstance(value["receipt"], str)):
            raise ValueError("The committed native rewind receipt has a different scope")
        body = b64decode(value["receipt"], validate=True)
        if not body:
            raise ValueError("Empty authoritative native rewind receipt")
        return TapeEntry(expected_ordinal, offset, stream.tell(), sha256(raw).hexdigest(), body)

    def _check_head(self, stream: BinaryIO, head: TapeHead) -> None:
        if stream.seek(0, os.SEEK_END) < head.extent:
            raise ValueError("The committed native rewind tape was truncated")
        if head.rows:
            stream.seek(head.tail_offset)
            tail = self._entry(stream, head, head.rows - 1, None)
            if (tail.end, tail.digest) != (head.extent, head.tail_digest):
                raise ValueError("The committed native rewind tape head changed")

    def stage(self, current: TapeHead, opaque_authoritative_receipt: bytes) -> TapeHead:
        if not opaque_authoritative_receipt:
            raise ValueError("The native authority did not return a replay receipt")
        record = {
            "version": 1, "timeline": self.timeline, "ordinal": current.rows,
            "previous": current.tail_digest, "receipt": b64encode(opaque_authoritative_receipt).decode("ascii"),
        }
        raw = json.dumps(record, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"
        mode = "r+b" if self._path.exists() else "x+b"
        with self._path.open(mode) as stream:
            self._check_head(stream, current)
            stream.seek(current.extent)
            # Bytes after the durable head belong to a failed unpublished write.
            stream.truncate()
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        return TapeHead(current.rows + 1, current.extent + len(raw), current.extent, sha256(raw).hexdigest())

    def committed(self, head: TapeHead, ancestor: TapeHead = TapeHead()) -> Iterator[TapeEntry]:
        """Start at an already verified paired checkpoint on this same branch."""
        if ancestor.rows > head.rows or ancestor.extent > head.extent:
            raise ValueError("The native rewind ancestor is outside this branch")
        if ancestor == head:
            return
        if ancestor.rows == head.rows:
            raise ValueError("The native rewind ancestor is outside this branch")
        with self._path.open("rb") as stream:
            self._check_head(stream, head)
            self._check_head(stream, ancestor)
            stream.seek(ancestor.extent)
            previous = ancestor.tail_digest
            for ordinal in range(ancestor.rows, head.rows):
                entry = self._entry(stream, head, ordinal, previous)
                previous = entry.digest
                yield entry
            if stream.tell() != head.extent or previous != head.tail_digest:
                raise ValueError("The verified native rewind tape did not reach its committed head")
