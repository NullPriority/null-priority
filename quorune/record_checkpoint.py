"""Canonical serialization of Game Record checkpoints and journals."""

from __future__ import annotations

import copy
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
from itertools import repeat
import json
import marshal
import os
from pathlib import Path
from shutil import copyfileobj
from typing import Any, Callable, Iterable, Mapping, Sequence

from .model import Event, EventJournal, GameState
from .record_trust import _canonical_hash
from .sealed_journal import OpportunityJournal, SealedJournal, SealedJournalRow
from .util import stable_json_bytes


RECORD_SCHEMA_VERSION = 3
RECORD_JOURNALS = ("commands.jsonl", "events.jsonl", "decisions.jsonl", "opportunities.jsonl")
_RECOVERABLE_JOURNAL_DIRECTORY: ContextVar[Path | None] = ContextVar(
    "recoverable_record_journal_directory", default=None,
)


@contextmanager
def recoverable_journal_appends(directory: Path):
    """Allow in-place appends while the record owner holds a rollback boundary."""
    token = _RECOVERABLE_JOURNAL_DIRECTORY.set(directory.resolve())
    try:
        yield
    finally:
        _RECOVERABLE_JOURNAL_DIRECTORY.reset(token)


def capability_id(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def checkpoint_state(state: GameState) -> dict[str, Any]:
    """Return authoritative state without logs or transport credentials."""
    return copy.deepcopy(state.to_dict(include_ephemeral=False, copy_journal_context=False))


def _normalize_checkpoint_payload(payload: dict[str, Any]) -> None:
    """Normalize a caller-owned top level for replay hashing."""
    events = payload.get("events")
    if type(events) is not list or events:
        payload["events"] = []
    capabilities = payload.get("capabilities")
    if type(capabilities) is not dict or capabilities:
        payload["capabilities"] = {}
    # Preserve command-hash compatibility with pre-monarch additive v3
    # checkpoints. Absence and the rules-defined initial ``None`` state are
    # equivalent; an actual designation remains authoritative and hashed.
    if payload.get("monarch") is None:
        payload.pop("monarch", None)


def _hash_checkpoint_payload(payload: dict[str, Any]) -> str:
    _normalize_checkpoint_payload(payload)
    opportunities = payload.get("action_opportunities")
    if type(opportunities) is OpportunityJournal and opportunities.shareable:
        return _hash_checkpoint_members(payload, payload, opportunities=opportunities)
    if _contains_encoded_opportunities(opportunities):
        return _hash_checkpoint_members(payload, payload)
    return _canonical_hash(payload)


def _contains_encoded_opportunities(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and type(value[0]) is SealedJournalRow


def _checkpoint_member_bytes(key: str, value: Any) -> bytes:
    if key == "action_opportunities" and _contains_encoded_opportunities(value):
        return b"[" + b",".join(
            row.canonical_bytes() if type(row) is SealedJournalRow else stable_json_bytes(row)
            for row in value
        ) + b"]"
    return stable_json_bytes(value)


def _checkpoint_members(payload, normalized, *, separate_opportunities):
    """Encode consecutive common fields together in the canonical JSON owner."""
    shared = {}
    for key in sorted(payload.keys() | normalized.keys()):
        if (type(key) is str and key != "action_opportunities" and key in payload
                and key in normalized and payload[key] is normalized[key]):
            shared[key] = payload[key]
            continue
        if shared:
            encoded = stable_json_bytes(shared)[1:-1]
            yield encoded, encoded
            shared.clear()
        if separate_opportunities and key == "action_opportunities":
            yield None, None
            continue
        member = stable_json_bytes(key) + b":"
        wire = member + _checkpoint_member_bytes(key, payload[key]) if key in payload else None
        if key in normalized:
            hashed = (wire if key in payload and payload[key] is normalized[key]
                      else member + _checkpoint_member_bytes(key, normalized[key]))
        else:
            hashed = None
        yield wire, hashed
    if shared:
        encoded = stable_json_bytes(shared)[1:-1]
        yield encoded, encoded


def _hash_checkpoint_members(
    payload: dict[str, Any], normalized: dict[str, Any], *,
    opportunities: OpportunityJournal | None = None, wire_parts: list[bytes] | None = None,
) -> str:
    opening = [b"{"] if opportunities is not None else None
    digest = hashlib.sha256(b"{")
    wire_separator = hash_separator = b""
    for wire, hashed in _checkpoint_members(
        payload, normalized, separate_opportunities=opportunities is not None,
    ):
        if wire_parts is not None and wire is not None:
            wire_parts.extend((wire_separator, wire))
            wire_separator = b","
        if wire is None and hashed is None:
            assert opening is not None and opportunities is not None
            opening.extend((hash_separator, b'"action_opportunities":['))
            digest = opportunities.hash_through_rows(b"".join(opening))
            digest.update(b"]")
            opening = None
        elif hashed is None:
            continue
        elif opening is not None:
            opening.extend((hash_separator, hashed))
        else:
            digest.update(hash_separator)
            digest.update(hashed)
        hash_separator = b","
    digest.update(b"}")
    return digest.hexdigest()


def authoritative_state_hash(state: GameState | Mapping[str, Any]) -> str:
    # Normalization mutates only the new top-level mapping. Nested values
    # are read by JSON encoding, so hashing does not require an isolated copy.
    payload = (
        state.to_dict(include_ephemeral=False, copy_journal_context=False)
        if isinstance(state, GameState) else dict(state)
    )
    return _hash_checkpoint_payload(payload)


def _checkpoint_metadata(state: GameState) -> dict[str, Any]:
    active_caps = []
    decision = state.pending_decision
    if decision:
        for cap in state.capabilities.values():
            if cap.decision_id == decision.decision_id and not cap.consumed:
                active_caps.append(
                    {
                        "id": capability_id(cap.token),
                        "decision_id": cap.decision_id,
                        "principal": cap.principal,
                        "actor": cap.actor,
                    }
                )
    return {
        "schema_version": RECORD_SCHEMA_VERSION,
        "kind": "authoritative-checkpoint",
        "active_capabilities": sorted(active_caps, key=lambda item: (item["principal"], item["id"])),
    }


def checkpoint_envelope(state: GameState, *, copy_state: bool = True) -> dict[str, Any]:
    payload = (
        checkpoint_state(state) if copy_state
        else state.to_dict(include_ephemeral=False, copy_journal_context=False)
    )
    return {
        **_checkpoint_metadata(state),
        "state_hash": _hash_checkpoint_payload(dict(payload)),
        "state": payload,
    }


def _encode_record_checkpoint(state: GameState, *, externalize_opportunities: bool = False) -> tuple[str, list[bytes]]:
    # The record writer owns the state while encoding it. Reuse canonical member
    # bytes for the wire state and hash, which differ only at the normalized keys.
    payload = state.to_dict(include_ephemeral=False, copy_journal_context=False)
    normalized = dict(payload)
    _normalize_checkpoint_payload(normalized)
    metadata = _checkpoint_metadata(state)
    opportunities = payload["action_opportunities"]
    external = externalize_opportunities and type(opportunities) is OpportunityJournal and opportunities.shareable
    if external:
        metadata["opportunity_journal_rows"] = len(opportunities)
    # All metadata keys sort before state, and state_hash sorts after state.
    parts = [stable_json_bytes(metadata)[:-1], b',"state":{']
    state_hash = _hash_checkpoint_members(
        payload, normalized, opportunities=opportunities if external else None, wire_parts=parts,
    )
    parts.append(f'}},"state_hash":"{state_hash}"}}'.encode("ascii"))
    return state_hash, parts


def _atomic_checkpoint(path: Path, parts: Iterable[bytes]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as handle:
        handle.writelines(parts)
    temporary.replace(path)


def _journal_encoder():
    return json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode


def _journal_packets(rows: Iterable[Mapping[str, Any]], encoded: Iterable[bytes | None] | None = None):
    encode = _journal_encoder()
    newline = os.linesep.encode("ascii")
    for row, packet in zip(rows, repeat(None) if encoded is None else encoded):
        if packet is None:
            packet = row.canonical_bytes() if type(row) is SealedJournalRow else encode(row).encode("utf-8")
        yield packet + newline


def _atomic_jsonl(
    path: Path, rows: Iterable[Mapping[str, Any]], *, seal: bool = False,
) -> str | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    packets = _journal_packets(rows)
    digest = None
    if seal:
        hasher = hashlib.sha256()
        with temporary.open("wb") as stream:
            for packet in packets:
                stream.write(packet)
                hasher.update(packet)
        digest = hasher.hexdigest()
    else:
        temporary.write_bytes(b"".join(packets))
    temporary.replace(path)
    return digest


@dataclass(frozen=True)
class _VerifiedJournalPrefix:
    path: Path
    file_version: tuple[int, int, int, int]
    rows: int
    hash_state: Any
    immutable_identity: object | None


class VerifiedJournalWriter:
    """Reuse a verified canonical JSONL prefix for one session journal."""

    def __init__(self) -> None:
        self._prefix: _VerifiedJournalPrefix | None = None
        self._event_projection: tuple[tuple[Path, object, str], int, SealedJournal] | None = None

    def write_events(
        self, path: Path, events: list[Event], trace_level: str,
        project: Callable[[Event], dict[str, Any] | None],
    ) -> None:
        if type(events) is not EventJournal or not events.shareable:
            self._event_projection = None
            self.write(path, [row for event in events if (row := project(event)) is not None])
            return
        key = (path, events.prefix_identity, trace_level)
        cached = self._event_projection
        count, rows = (cached[1], cached[2]) if cached is not None and cached[0] == key else (0, SealedJournal())
        rows.extend([row for event in events[count:] if (row := project(event)) is not None])
        events.protect_verified_prefix(len(events))
        self._event_projection = (key, len(events), rows)
        self.write(path, rows)

    @staticmethod
    def _file_version(stat: os.stat_result) -> tuple[int, int, int, int]:
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    def write(self, path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
        prefix, self._prefix = self._prefix, None
        if len(rows) < 128:
            _atomic_jsonl(path, rows)
            return
        if prefix is not None and (prefix.path != path or prefix.rows > len(rows)):
            prefix = None
        count = prefix.rows if prefix is not None else 0
        suffix = rows[count:]

        # Marshal supplies a fast, type-sensitive, process-local fingerprint.
        # The on-disk representation is still canonical JSON Lines.
        identity = rows.prefix_identity if type(rows) in (OpportunityJournal, SealedJournal) and rows.shareable else None
        encoded_suffix = []
        try:
            if prefix is not None and identity is not None and identity is prefix.immutable_identity:
                digest = prefix.hash_state.copy()
                prefix_matches = True
            else:
                digest = hashlib.sha256()
                for row in rows[:count]:
                    digest.update(row.canonical_bytes() if type(row) is SealedJournalRow else marshal.dumps(row))
                prefix_matches = prefix is not None and digest.digest() == prefix.hash_state.digest()
            for row in suffix:
                packet = row.canonical_bytes() if type(row) is SealedJournalRow else None
                encoded_suffix.append(packet)
                digest.update(marshal.dumps(row) if packet is None else packet)
        except ValueError:
            _atomic_jsonl(path, rows)
            return

        unchanged = (prefix is not None and prefix_matches and not suffix
                     and self._matches_file(path, prefix.file_version))
        if unchanged:
            file_version = prefix.file_version
        else:
            if not (prefix_matches and prefix is not None and suffix
                    and self._write_suffix(path, prefix.file_version, _journal_packets(suffix, encoded_suffix))):
                _atomic_jsonl(path, rows)
            file_version = self._file_version(path.stat())
        if identity is not None:
            rows.protect_verified_prefix(len(rows))
        self._prefix = _VerifiedJournalPrefix(path, file_version, len(rows), digest, identity)

    def _matches_file(self, path: Path, version: tuple[int, int, int, int]) -> bool:
        try:
            return self._file_version(path.stat()) == version
        except FileNotFoundError:
            return False

    def _write_suffix(self, path: Path, version: tuple[int, int, int, int], packets: Iterable[bytes]) -> bool:
        directory = _RECOVERABLE_JOURNAL_DIRECTORY.get()
        if directory is None or path.name not in RECORD_JOURNALS or path.parent.resolve() != directory:
            return self._copy_prefix(path, version, packets)
        try:
            handle = path.open("r+b")
        except FileNotFoundError:
            return False
        with handle:
            if self._file_version(os.fstat(handle.fileno())) != version:
                return False
            handle.seek(0, os.SEEK_END)
            handle.write(b"".join(packets))
            handle.flush()
            os.fsync(handle.fileno())
        return True

    def _copy_prefix(
        self, path: Path, version: tuple[int, int, int, int], packets: Iterable[bytes],
    ) -> bool:
        try:
            source = path.open("rb")
        except FileNotFoundError:
            return False
        temporary = path.with_suffix(path.suffix + ".tmp")
        with source:
            if self._file_version(os.fstat(source.fileno())) != version:
                return False
            with temporary.open("wb") as dest:
                copyfileobj(source, dest, 1024 * 1024)
                dest.writelines(packets)
        temporary.replace(path)
        return True
