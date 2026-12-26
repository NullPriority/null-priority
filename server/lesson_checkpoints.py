"""Private practice snapshots. A fork receives a new game ID and fresh capabilities."""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
from pathlib import Path
from threading import Lock
from uuid import uuid4

from quorune import CommanderEngine, CommanderSession
from quorune.record import database_fingerprint
from quorune.record_checkpoint import authoritative_state_hash, checkpoint_envelope
from quorune.session import _state_projector

from .json_io import compact_json
from .lesson_positions import TOPICS, play_to_start, reached
from .store import StoreConflict

_LOCKS = {topic: Lock() for topic in TOPICS}
_LOG = logging.getLogger(__name__)


def input_key(session, topic):
    """The seed, deck ordering, verified card programs and catalog all affect the position."""
    key = {
        "version": 1,
        "topic": topic,
        "catalog": database_fingerprint(session.card_db)["metadata_hash"],
        "programs": session.engine.semantics.card_program_fingerprints(),
        "decks": session.deck_provenance,
        "config": session.state.to_dict(include_ephemeral=False, copy_journal_context=False)["config"],
    }
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode("utf-8")).hexdigest()


def _load(path, key):
    if path.is_file():
        try:
            saved = json.loads(gzip.decompress(path.read_bytes()))
            if saved["input"] != key:
                return None
            checkpoint = saved["checkpoint"]
            if authoritative_state_hash(checkpoint["state"]) == checkpoint["state_hash"]:
                return checkpoint
        except (KeyError, TypeError, ValueError, EOFError, OSError):
            _LOG.warning("Rebuilding an unreadable lesson checkpoint.")
    return None


def save_checkpoint(path, key, checkpoint):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        payload = compact_json({"input": key, "checkpoint": checkpoint}).encode("utf-8")
        temporary.write_bytes(gzip.compress(payload))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def fork_lesson(session, topic, game_root):
    if topic not in TOPICS:
        return session
    path = Path(game_root).parent / "tutorial-positions" / f"{topic}.json.gz"
    game_id = session.state.game_id
    key = input_key(session, topic)
    with _LOCKS[topic]:
        checkpoint = _load(path, key)
        if checkpoint is None:
            play_to_start(session, topic)
            checkpoint = checkpoint_envelope(session.state)
            save_checkpoint(path, key, checkpoint)
    state = type(session.state).from_dict(checkpoint["state"])
    if not state.pending_decision or not reached(topic, state, "A") or state.pending_decision.actors != ["A"]:
        raise StoreConflict("Practice checkpoint needs to be regenerated.")
    state.game_id = game_id
    engine = CommanderEngine(session.card_db, state, session.engine.semantics)
    engine.permissions.reissue_pending()
    return CommanderSession(
        card_db=session.card_db, engine=engine, projector=_state_projector(session.card_db, engine),
        initial_checkpoint=checkpoint_envelope(state), deck_provenance=session.deck_provenance,
        pilot_profiles=session.pilot_profiles, profile_validation=session.profile_validation,
    )
