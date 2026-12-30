"""Standalone Python test-vector exporter for Rust differential verification.

Captures real reference games from ``quorune`` (via ``capture_vector(...)``,
pytest plugin hooks, or an existing saved record directory) into compact,
canonical JSONL vectors matching the Rust differential runner schema.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterator, Mapping, Sequence


SCHEMA_VERSION = 1
REDACTED = "[REDACTED]"
REQUIRED_VECTOR_KEYS = (
    "schema",
    "id",
    "setup",
    "commands",
    "rejected_attempts",
    "expected_events_count",
    "expected_privacy_sentinels",
    "expected_outcome",
    "expected_final_hash",
)

_SENSITIVE_KEY_EXACT = frozenset({
    "authorization",
    "auth_token",
    "access_token",
    "api_key",
    "bearer",
    "bearer_token",
    "capability",
    "client_secret",
    "cookie",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "session_token",
    "set-cookie",
    "token",
    "transport_bearer",
    "x-api-key",
})
_SENSITIVE_KEY_SUFFIXES = ("_token", "_secret", "_password", "_bearer", "_api_key")
_BEARER_VALUE_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=~]+")
_JWT_VALUE_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

_ACTIVE_OUTPUT_PATH: ContextVar[Path | None] = ContextVar(
    "quorune_export_vectors_output", default=None,
)
_PLUGIN_OUTPUT_PATH: Path | None = None


def canonical_json_bytes(value: Any) -> bytes:
    """Encode ``value`` as deterministic canonical UTF-8 JSON bytes."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def canonical_json_str(value: Any) -> str:
    """Encode ``value`` as a deterministic canonical JSON string."""
    return canonical_json_bytes(value).decode("utf-8")


def canonical_sha256(value: Any) -> str:
    """Return lowercase SHA-256 hex digest of ``canonical_json_bytes(value)``."""
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    if lowered in _SENSITIVE_KEY_EXACT:
        return True
    return lowered.endswith(_SENSITIVE_KEY_SUFFIXES)


def _scrub_string(text: str) -> str:
    text = _BEARER_VALUE_RE.sub(f"Bearer {REDACTED}", text)
    return _JWT_VALUE_RE.sub(REDACTED, text)


def _to_json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        return {str(k): _to_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_to_json_value(item) for item in value]
        return sorted(items, key=canonical_json_str)
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return _to_json_value(value.to_dict())
    return str(value)


def redact_sensitive(value: Any) -> Any:
    """Recursively convert to JSON-safe data and redact bearer/token secrets."""
    plain = _to_json_value(value)
    if isinstance(plain, str):
        return _scrub_string(plain)
    if isinstance(plain, list):
        return [redact_sensitive(item) for item in plain]
    if isinstance(plain, dict):
        cleaned: dict[str, Any] = {}
        for key, item in plain.items():
            key_str = str(key)
            if key_str.lower() == "capabilities" and isinstance(item, dict):
                # Never retain raw capability tokens used as map keys.
                cleaned[key_str] = {}
            elif _is_sensitive_key(key_str) and item is not None:
                cleaned[key_str] = REDACTED
            else:
                cleaned[key_str] = redact_sensitive(item)
        return cleaned
    return plain


def find_unredacted_secrets(value: Any, path: str = "$") -> list[str]:
    """Return dotted JSON paths containing apparent unredacted credentials."""
    findings: list[str] = []
    if isinstance(value, str):
        scrubbed = _scrub_string(value)
        if scrubbed != value:
            findings.append(path)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            findings.extend(find_unredacted_secrets(item, f"{path}[{idx}]"))
    elif isinstance(value, dict):
        for key, item in value.items():
            key_str = str(key)
            child = f"{path}.{key_str}"
            if key_str.lower() == "capabilities" and isinstance(item, dict) and item:
                findings.append(child)
            elif _is_sensitive_key(key_str) and item not in (None, "", REDACTED):
                findings.append(child)
            else:
                findings.extend(find_unredacted_secrets(item, child))
    return findings


def _state_dict(state: Any) -> dict[str, Any]:
    if hasattr(state, "to_dict") and callable(state.to_dict):
        try:
            raw = state.to_dict(include_ephemeral=False, copy_journal_context=False)
        except TypeError:
            raw = state.to_dict()
        return raw if isinstance(raw, dict) else {}
    if isinstance(state, Mapping):
        return dict(state)
    return {}


def state_hash(state: Any) -> str:
    """Compute authoritative SHA-256 state hash matching ``quorune`` when available."""
    try:
        from quorune.record_checkpoint import authoritative_state_hash

        return authoritative_state_hash(state)
    except Exception:
        payload = _state_dict(state)
        payload.pop("events", None)
        payload["events"] = []
        payload["capabilities"] = {}
        if payload.get("monarch") is None:
            payload.pop("monarch", None)
        return canonical_sha256(redact_sensitive(payload))


_SLOT_REF_RE = re.compile(r"^[A-F]\d+$")


def _card_descriptor(card: Any, *, fallback_id: str | None = None) -> dict[str, Any]:
    """Extract real printed card name + Oracle ID from a CardInstance or mapping.

    Never places a seat-prefixed slot ref (e.g. ``A01``..``A100``) into ``name``.
    """
    if isinstance(card, Mapping):
        raw_ref = card.get("ref") or card.get("object_id") or fallback_id
        oracle_id = card.get("oracle_id")
        printed_name = card.get("printed_name")
        if not isinstance(printed_name, str) or not printed_name.strip():
            candidate = card.get("name")
            if isinstance(candidate, str) and candidate.strip() and not _SLOT_REF_RE.fullmatch(candidate.strip()):
                printed_name = candidate
            else:
                printed_name = None
    else:
        raw_ref = getattr(card, "ref", None) or getattr(card, "object_id", None) or fallback_id
        oracle_id = getattr(card, "oracle_id", None)
        printed_name = getattr(card, "printed_name", None)
        if not isinstance(printed_name, str) or not printed_name.strip():
            candidate = getattr(card, "name", None)
            if isinstance(candidate, str) and candidate.strip() and not _SLOT_REF_RE.fullmatch(candidate.strip()):
                printed_name = candidate
            else:
                printed_name = None

    entry: dict[str, Any] = {}
    if isinstance(printed_name, str) and printed_name.strip():
        entry["name"] = printed_name.strip()
    if isinstance(oracle_id, str) and oracle_id.strip():
        entry["oracle_id"] = oracle_id.strip()
    if isinstance(raw_ref, str) and raw_ref.strip():
        entry["ref"] = raw_ref.strip()
    return entry


def extract_decks_from_state(state: Any) -> dict[str, dict[str, Any]] | None:
    """Build ``setup.decks`` mapping with real printed names and Oracle IDs."""
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    deck_names = getattr(state, "deck_names", None) or {}
    if not isinstance(players, Mapping) or not isinstance(cards, Mapping) or not cards:
        return None

    decks: dict[str, dict[str, Any]] = {}
    for seat in sorted(str(s) for s in players):
        player = players[seat]
        zones = getattr(player, "zones", None) or {}
        command_ids = list(zones.get("command", ()) or ())
        library_ids = list(zones.get("library", ()) or ())
        commanders = [
            _card_descriptor(cards[cid], fallback_id=str(cid))
            for cid in command_ids
            if cid in cards
        ]
        library = [
            _card_descriptor(cards[cid], fallback_id=str(cid))
            for cid in library_ids
            if cid in cards
        ]
        if not commanders and not library:
            continue
        decks[seat] = {
            "label": str(deck_names.get(seat) or seat),
            "commanders": commanders,
            "library": library,
        }
    return decks or None


def _extract_setup(session: Any, *, seed: Any = None, decks: Any = None) -> dict[str, Any]:
    state = getattr(session, "state", None)
    data = _state_dict(state) if state is not None else {}
    config = redact_sensitive(data.get("config", {}))
    players = {}
    raw_players = data.get("players", {})
    if isinstance(raw_players, Mapping):
        for seat, info in sorted(raw_players.items()):
            if isinstance(info, Mapping):
                players[str(seat)] = {
                    "life": info.get("life"),
                    "name": info.get("name"),
                    "seat": info.get("seat", seat),
                }
    setup: dict[str, Any] = {
        "seed": seed if seed is not None else (config.get("seed") if isinstance(config, dict) else None),
        "turn_order": list(data.get("turn_order", ())),
        "players": players,
        "config": config,
        "deck_names": redact_sensitive(data.get("deck_names", {})),
        "initial_state_hash": state_hash(state) if state is not None else None,
        "initial_revision": data.get("revision", 0),
    }
    if decks is not None:
        setup["decks"] = redact_sensitive(decks)
    else:
        extracted = extract_decks_from_state(state) if state is not None else None
        if extracted is not None:
            setup["decks"] = redact_sensitive(extracted)
        elif hasattr(session, "deck_provenance") and session.deck_provenance:
            setup["deck_provenance"] = redact_sensitive(session.deck_provenance)
    return redact_sensitive(setup)


def _extract_outcome(state: Any) -> dict[str, Any]:
    if state is None:
        return {}
    players = getattr(state, "players", None) or {}
    life_totals = {
        str(seat): getattr(player, "life", None)
        for seat, player in sorted(players.items())
    }
    return {
        "game_over": bool(getattr(state, "game_over", False)),
        "winner": getattr(state, "winner", None),
        "draw": bool(getattr(state, "draw", False)),
        "eliminated_players": list(getattr(state, "eliminated_players", ()) or ()),
        "turn_sequence": getattr(state, "turn_sequence", None),
        "phase": getattr(state, "phase", None),
        "step": getattr(state, "step", None),
        "revision": getattr(state, "revision", 0),
        "life_totals": life_totals,
    }


def _collect_strings(value: Any, out: set[str]) -> None:
    if isinstance(value, str):
        out.add(value)
    elif isinstance(value, list):
        for item in value:
            _collect_strings(item, out)
    elif isinstance(value, dict):
        for item in value.values():
            _collect_strings(item, out)


def _decision_owner(state: Any) -> str | None:
    pending = getattr(state, "pending_decision", None)
    if pending is None:
        return None
    for attr in ("actor", "player", "decision_owner"):
        owner = getattr(pending, attr, None)
        if isinstance(owner, str) and owner:
            return owner
    actors = getattr(pending, "actors", None)
    if isinstance(actors, (list, tuple)) and len(actors) == 1 and isinstance(actors[0], str):
        return actors[0]
    return None


def _extract_choices(state: Any) -> dict[str, Any] | None:
    pending = getattr(state, "pending_decision", None)
    if pending is None:
        return None
    raw = pending.to_dict() if hasattr(pending, "to_dict") and callable(pending.to_dict) else {}
    return redact_sensitive({
        "decision_id": getattr(pending, "decision_id", raw.get("decision_id")),
        "kind": getattr(pending, "kind", raw.get("kind")),
        "owner": _decision_owner(state),
        "options": raw.get("options") or raw.get("allowed_actions"),
    })


def extract_privacy_sentinels(session: Any) -> dict[str, Any]:
    """Capture hidden-info privacy invariants across seats and spectator views."""
    state = getattr(session, "state", None)
    if state is None:
        return {"seats": [], "hidden_refs_by_seat": {}, "spectator_has_decision": False, "leaks": []}
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    seats = sorted(str(seat) for seat in players)
    hidden_refs_by_seat: dict[str, list[str]] = {}
    hidden_counts_by_seat: dict[str, dict[str, int]] = {}
    for seat in seats:
        player = players[seat]
        zones = getattr(player, "zones", None) or {}
        hand_ids = [str(cid) for cid in zones.get("hand", ())]
        lib_ids = [str(cid) for cid in zones.get("library", ())]
        hidden_counts_by_seat[seat] = {"hand": len(hand_ids), "library": len(lib_ids)}
        refs = sorted(set(hand_ids + lib_ids))
        hidden_refs_by_seat[seat] = refs

    leaks: list[dict[str, str]] = []
    spectator_has_decision = False
    viewer_digests: dict[str, str] = {}
    if hasattr(session, "packet") and callable(session.packet):
        try:
            spec_pkt = redact_sensitive(session.packet("spectator", full=True))
            viewer_digests["spectator"] = canonical_sha256(spec_pkt)
            spectator_has_decision = bool(spec_pkt.get("decision"))
            spec_strings: set[str] = set()
            _collect_strings(spec_pkt, spec_strings)
            for seat, refs in hidden_refs_by_seat.items():
                for ref in refs:
                    if ref in spec_strings:
                        leaks.append({"viewer": "spectator", "owner": seat, "ref": ref})
        except Exception:
            pass
        for seat in seats:
            try:
                pkt = redact_sensitive(session.packet(f"pilot:{seat}", full=True))
                viewer_digests[f"pilot:{seat}"] = canonical_sha256(pkt)
                seen: set[str] = set()
                _collect_strings(pkt, seen)
                for other_seat, refs in hidden_refs_by_seat.items():
                    if other_seat == seat:
                        continue
                    for ref in refs:
                        if ref in seen:
                            leaks.append({"viewer": f"pilot:{seat}", "owner": other_seat, "ref": ref})
            except Exception:
                continue

    # Store compact SHA-256 hashes of hidden object ids alongside counts so
    # vectors remain compact and verify non-leakage without exposing secrets.
    hidden_ref_digests = {
        seat: [hashlib.sha256(ref.encode("utf-8")).hexdigest()[:16] for ref in refs]
        for seat, refs in hidden_refs_by_seat.items()
    }
    return {
        "decision_owner": _decision_owner(state),
        "hidden_counts_by_seat": hidden_counts_by_seat,
        "hidden_ref_digests_by_seat": hidden_ref_digests,
        "hidden_refs_total": sum(len(refs) for refs in hidden_refs_by_seat.values()),
        "leaks": leaks,
        "seats": seats,
        "spectator_has_decision": spectator_has_decision,
        "viewer_digests": viewer_digests,
        "cards_indexed": len(cards),
    }


def _digest_without_self(vector: Mapping[str, Any]) -> str:
    body = {k: v for k, v in vector.items() if k != "vector_sha256"}
    return canonical_sha256(body)


def finalize_vector(vector: Mapping[str, Any]) -> dict[str, Any]:
    """Redact, validate required keys, and attach deterministic ``vector_sha256``."""
    cleaned = redact_sensitive(dict(vector))
    cleaned["schema"] = SCHEMA_VERSION
    missing = [key for key in REQUIRED_VECTOR_KEYS if key not in cleaned]
    if missing:
        raise ValueError(f"Vector missing required keys: {', '.join(missing)}")
    cleaned["vector_sha256"] = _digest_without_self(cleaned)
    return cleaned


def append_vector(vector: Mapping[str, Any], output_path: Path | str) -> dict[str, Any]:
    """Finalize and append one canonical JSONL line to ``output_path``."""
    finalized = finalize_vector(vector)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json_str(finalized) + "\n")
    return finalized


def write_jsonl(vectors: Sequence[Mapping[str, Any]], output_path: Path | str) -> list[dict[str, Any]]:
    """Overwrite ``output_path`` with canonical finalized JSONL vector lines."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    finalized_rows: list[dict[str, Any]] = []
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for vector in vectors:
            row = finalize_vector(vector)
            finalized_rows.append(row)
            handle.write(canonical_json_str(row) + "\n")
    return finalized_rows


def active_output_path() -> Path | None:
    """Return the active vector output path from context or pytest option."""
    return _ACTIVE_OUTPUT_PATH.get() or _PLUGIN_OUTPUT_PATH


def pytest_addoption(parser: Any) -> None:
    """Register ``--export-vectors`` for pytest-driven reference captures."""
    group = parser.getgroup("quorune-vectors", "Export reference game test vectors")
    group.addoption(
        "--export-vectors",
        action="store",
        default=None,
        dest="export_vectors",
        help="Append captured JSONL differential test vectors to this path.",
    )


def pytest_configure(config: Any) -> None:
    """Activate the configured JSONL destination for the pytest session."""
    global _PLUGIN_OUTPUT_PATH
    dest = config.getoption("export_vectors", default=None)
    _PLUGIN_OUTPUT_PATH = Path(dest) if dest else None


def pytest_unconfigure(config: Any) -> None:
    """Clear the session-scoped pytest export destination."""
    global _PLUGIN_OUTPUT_PATH
    _PLUGIN_OUTPUT_PATH = None


class VectorRecorder:
    """Collects one reference game's setup, command tape, rejections, and expectations."""

    def __init__(
        self,
        vector_id: str,
        session: Any = None,
        *,
        setup: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        _orig_act: Any = None,
    ) -> None:
        self.vector_id = vector_id
        self.session = session
        self.setup = setup if setup is not None else {}
        self.metadata = metadata if metadata is not None else {}
        self._orig_act = _orig_act
        self.commands: list[dict[str, Any]] = []
        self.rejected_attempts: list[dict[str, Any]] = []
        self.checkpoints: list[dict[str, Any]] = []
        self.choices: list[dict[str, Any]] = []
        self.visibility: list[dict[str, Any]] = []
        self.data: dict[str, Any] | None = None

    def checkpoint(self, label: str) -> dict[str, Any]:
        """Record a labeled authoritative checkpoint from the attached session."""
        if self.session is None:
            raise ValueError("VectorRecorder.checkpoint requires an attached session")
        state = self.session.state
        entry = {
            "label": label,
            "revision": getattr(state, "revision", 0),
            "events_count": len(getattr(state, "events", ()) or ()),
            "state_hash": state_hash(state),
            "choices": _extract_choices(state),
            "decision_owner": _decision_owner(state),
        }
        self.checkpoints.append(redact_sensitive(entry))
        return entry

    def record_command(
        self,
        *,
        principal: str,
        response: Mapping[str, Any],
        result: Any,
        before_hash: str | None = None,
        after_hash: str | None = None,
        client_command_id: str | None = None,
    ) -> None:
        """Record an accepted or rejected command submission."""
        ok = bool(getattr(result, "ok", False))
        summary = str(getattr(result, "summary", ""))
        event_ids = list(getattr(result, "event_ids", ()) or ())
        state_changed = bool(getattr(result, "state_changed", ok))
        entry = redact_sensitive({
            "sequence": len(self.commands) + len(self.rejected_attempts) + 1,
            "principal": principal,
            "client_command_id": client_command_id,
            "response": dict(response),
            "ok": ok,
            "state_changed": state_changed,
            "event_ids": event_ids,
            "summary": summary,
            "before_hash": before_hash,
            "after_hash": after_hash,
        })
        if ok:
            self.commands.append(entry)
        else:
            entry["unchanged"] = (
                before_hash == after_hash
                if before_hash is not None and after_hash is not None
                else not state_changed
            )
            self.rejected_attempts.append(entry)

    def record_rejection(
        self,
        *,
        principal: str,
        response: Mapping[str, Any],
        error: str,
        before_hash: str | None = None,
        after_hash: str | None = None,
    ) -> None:
        """Record an explicit rejected attempt (e.g., stale revision or bad selection)."""
        self.rejected_attempts.append(redact_sensitive({
            "sequence": len(self.commands) + len(self.rejected_attempts) + 1,
            "principal": principal,
            "response": dict(response),
            "ok": False,
            "state_changed": False,
            "summary": error,
            "before_hash": before_hash,
            "after_hash": after_hash,
            "unchanged": before_hash == after_hash if before_hash is not None and after_hash is not None else True,
        }))

    def act(
        self,
        principal: str,
        response: Mapping[str, Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Invoke ``self.session.act(...)`` and record the transition (works on slotted sessions)."""
        if self.session is None:
            raise ValueError("VectorRecorder.act requires an attached session")
        before = state_hash(self.session.state)
        fn = self._orig_act if self._orig_act is not None else self.session.act
        result = fn(principal, response, *args, **kwargs)
        after = state_hash(self.session.state)
        self.record_command(
            principal=principal,
            response=response,
            result=result,
            before_hash=before,
            after_hash=after,
            client_command_id=kwargs.get("client_command_id"),
        )
        choice = _extract_choices(self.session.state)
        if choice is not None:
            self.choices.append(choice)
        return result

    def record_visibility(self, label: str = "final") -> dict[str, Any]:
        """Record a privacy/visibility snapshot from the attached session."""
        if self.session is None:
            raise ValueError("VectorRecorder.record_visibility requires an attached session")
        snap = extract_privacy_sentinels(self.session)
        self.visibility.append({"label": label, **snap})
        return snap

    def build(self) -> dict[str, Any]:
        """Build and finalize the canonical vector dictionary."""
        state = getattr(self.session, "state", None) if self.session is not None else None
        events = getattr(state, "events", ()) or () if state is not None else ()
        privacy = extract_privacy_sentinels(self.session) if self.session is not None else {
            "seats": [],
            "hidden_counts_by_seat": {},
            "hidden_ref_digests_by_seat": {},
            "hidden_refs_total": 0,
            "leaks": [],
            "spectator_has_decision": False,
            "viewer_digests": {},
        }
        payload: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "id": self.vector_id,
            "setup": self.setup,
            "commands": self.commands,
            "rejected_attempts": self.rejected_attempts,
            "expected_events_count": len(events),
            "expected_privacy_sentinels": privacy,
            "expected_outcome": _extract_outcome(state),
            "expected_final_hash": state_hash(state) if state is not None else "",
        }
        if self.checkpoints:
            payload["checkpoints"] = self.checkpoints
        if self.choices:
            payload["choices"] = self.choices
        if self.visibility:
            payload["visibility"] = self.visibility
        if self.metadata:
            payload["metadata"] = redact_sensitive(self.metadata)
        self.data = finalize_vector(payload)
        return self.data


@contextmanager
def capture_vector(
    vector_id: str,
    session: Any = None,
    service: Any = None,
    *,
    output_path: Path | str | None = None,
    seed: Any = None,
    decks: Any = None,
    metadata: Mapping[str, Any] | None = None,
    auto_flush: bool = True,
) -> Iterator[VectorRecorder]:
    """Context manager wrapping ``session.act`` / ``service.command`` to capture a vector."""
    target_session = session if session is not None else getattr(service, "session", None)
    setup = _extract_setup(target_session, seed=seed, decks=decks) if target_session is not None else {}
    recorder = VectorRecorder(
        vector_id=vector_id,
        session=target_session,
        setup=setup,
        metadata=dict(metadata or {}),
    )
    if target_session is not None:
        recorder.checkpoint("initial")
        initial_choice = _extract_choices(target_session.state)
        if initial_choice is not None:
            recorder.choices.append(initial_choice)

    orig_act = getattr(target_session, "act", None) if target_session is not None else None
    orig_cmd = getattr(service, "command", None) if service is not None else None
    recorder._orig_act = orig_act
    patched_act = False
    patched_cmd = False

    if orig_act is not None and callable(orig_act):
        def _wrapped_act(principal: str, response: Mapping[str, Any], *args: Any, **kwargs: Any) -> Any:
            return recorder.act(principal, response, *args, **kwargs)

        try:
            target_session.act = _wrapped_act
            patched_act = True
        except (AttributeError, TypeError):
            # Slotted sessions (e.g. real CommanderSession) are read-only;
            # callers invoke ``recorder.act(...)`` directly instead.
            pass

    if orig_cmd is not None and callable(orig_cmd):
        def _wrapped_command(principal: str, envelope: Any, *args: Any, **kwargs: Any) -> Any:
            before = state_hash(target_session.state) if target_session is not None else None
            receipt = orig_cmd(principal, envelope, *args, **kwargs)
            after = state_hash(target_session.state) if target_session is not None else None
            raw_env = envelope.to_dict() if hasattr(envelope, "to_dict") else (
                dict(envelope) if isinstance(envelope, Mapping) else {
                    "decision_id": getattr(envelope, "decision_id", None),
                    "action_id": getattr(envelope, "action_id", None),
                    "expected_view_revision": getattr(envelope, "expected_view_revision", None),
                    "choices": getattr(envelope, "choices", {}),
                }
            )
            recorder.record_command(
                principal=principal,
                response=raw_env,
                result=receipt,
                before_hash=before,
                after_hash=after,
                client_command_id=getattr(envelope, "command_id", None),
            )
            return receipt

        try:
            service.command = _wrapped_command
            patched_cmd = True
        except (AttributeError, TypeError):
            pass

    try:
        yield recorder
    finally:
        if patched_act and target_session is not None and orig_act is not None:
            target_session.act = orig_act
        if patched_cmd and service is not None and orig_cmd is not None:
            service.command = orig_cmd
        if target_session is not None:
            recorder.checkpoint("final")
            recorder.record_visibility("final")
        finalized = recorder.build()
        dest = Path(output_path) if output_path is not None else active_output_path()
        if auto_flush and dest is not None:
            append_vector(finalized, dest)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def export_record_dir(record_dir: Path | str, *, vector_id: str | None = None) -> dict[str, Any]:
    """Convert an existing saved ``quorune`` record directory into a canonical vector."""
    root = Path(record_dir)
    manifest = _read_json(root / "manifest.json") if (root / "manifest.json").exists() else {}
    initial = _read_json(root / "initial.json") if (root / "initial.json").exists() else {}
    final_path = root / "final.json"
    final_state = _read_json(final_path) if final_path.exists() else {}
    command_rows = _read_jsonl(root / "commands.jsonl")
    decision_rows = _read_jsonl(root / "decisions.jsonl")
    event_rows = _read_jsonl(root / "events.jsonl")

    commands = [redact_sensitive(row) for row in command_rows]
    rejected = [redact_sensitive(row) for row in decision_rows if row.get("accepted") is False]
    init_state = initial.get("state", initial) if isinstance(initial, dict) else {}
    end_state = final_state.get("state", final_state) if isinstance(final_state, dict) else {}

    setup = redact_sensitive({
        "seed": (init_state.get("config") or {}).get("seed") if isinstance(init_state, dict) else None,
        "turn_order": init_state.get("turn_order", []) if isinstance(init_state, dict) else [],
        "players": init_state.get("players", {}) if isinstance(init_state, dict) else {},
        "config": init_state.get("config", {}) if isinstance(init_state, dict) else {},
        "deck_names": init_state.get("deck_names", {}) if isinstance(init_state, dict) else {},
        "initial_state_hash": manifest.get("initial_state_hash") or (
            canonical_sha256(redact_sensitive(init_state)) if init_state else None
        ),
    })
    players = end_state.get("players", {}) if isinstance(end_state, dict) else {}
    outcome = redact_sensitive({
        "game_over": bool(end_state.get("game_over", False)) if isinstance(end_state, dict) else False,
        "winner": end_state.get("winner") if isinstance(end_state, dict) else None,
        "draw": bool(end_state.get("draw", False)) if isinstance(end_state, dict) else False,
        "revision": end_state.get("revision", manifest.get("final_revision", 0)) if isinstance(end_state, dict) else 0,
        "life_totals": {
            str(seat): info.get("life")
            for seat, info in sorted(players.items())
            if isinstance(info, Mapping)
        } if isinstance(players, Mapping) else {},
    })
    final_hash = (
        manifest.get("final_state_hash")
        or (canonical_sha256(redact_sensitive(end_state)) if end_state else "")
    )
    return finalize_vector({
        "schema": SCHEMA_VERSION,
        "id": vector_id or root.name,
        "setup": setup,
        "commands": commands,
        "rejected_attempts": rejected,
        "expected_events_count": len(event_rows) if event_rows else int(manifest.get("event_count", 0)),
        "expected_privacy_sentinels": {
            "seats": sorted(str(s) for s in players) if isinstance(players, Mapping) else [],
            "leaks": [],
            "spectator_has_decision": False,
        },
        "expected_outcome": outcome,
        "expected_final_hash": str(final_hash),
    })


def verify_jsonl(path: Path | str) -> dict[str, Any]:
    """Validate schema keys, canonical formatting, redaction, and SHA-256 digests."""
    target = Path(path)
    errors: list[str] = []
    count = 0
    for lineno, raw in enumerate(target.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        count += 1
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"line {lineno}: invalid JSON: {exc}")
            continue
        if not isinstance(row, dict):
            errors.append(f"line {lineno}: expected JSON object")
            continue
        if row.get("schema") != SCHEMA_VERSION:
            errors.append(f"line {lineno}: schema must be {SCHEMA_VERSION}")
        missing = [key for key in REQUIRED_VECTOR_KEYS if key not in row]
        if missing:
            errors.append(f"line {lineno}: missing keys: {', '.join(missing)}")
        if raw != canonical_json_str(row):
            errors.append(f"line {lineno}: non-canonical JSON encoding")
        digest = row.get("vector_sha256")
        if not isinstance(digest, str) or not _SHA256_HEX_RE.fullmatch(digest):
            errors.append(f"line {lineno}: missing or invalid vector_sha256")
        elif digest != _digest_without_self(row):
            errors.append(f"line {lineno}: vector_sha256 mismatch")
        leaks = find_unredacted_secrets(row)
        if leaks:
            errors.append(f"line {lineno}: unredacted secrets at {', '.join(leaks)}")
    return {"ok": not errors, "count": count, "errors": errors}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export and verify Rust differential test vectors.")
    sub = parser.add_subparsers(dest="command", required=True)

    exp = sub.add_parser("export-record", help="Export a saved quorune game record directory to JSONL.")
    exp.add_argument("record_dir", type=Path)
    exp.add_argument("--output", "-o", type=Path, required=True)
    exp.add_argument("--id", dest="vector_id", default=None)
    exp.add_argument("--append", action="store_true")

    ver = sub.add_parser("verify", help="Verify canonical JSONL vector schema, redaction, and SHA-256 digests.")
    ver.add_argument("path", type=Path)

    summ = sub.add_parser("summarize", help="Print compact stats for a JSONL vector file.")
    summ.add_argument("path", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "export-record":
        vector = export_record_dir(args.record_dir, vector_id=args.vector_id)
        row = append_vector(vector, args.output) if args.append else write_jsonl([vector], args.output)[0]
        print(canonical_json_str({"id": row["id"], "vector_sha256": row["vector_sha256"], "output": str(args.output)}))
        return 0
    if args.command == "verify":
        report = verify_jsonl(args.path)
        print(canonical_json_str(report))
        return 0 if report["ok"] else 1
    if args.command == "summarize":
        rows = _read_jsonl(args.path)
        print(canonical_json_str({
            "count": len(rows),
            "commands": sum(len(r.get("commands", ())) for r in rows),
            "rejected_attempts": sum(len(r.get("rejected_attempts", ())) for r in rows),
            "ids": [r.get("id") for r in rows],
            "digests": [r.get("vector_sha256") for r in rows],
        }))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
