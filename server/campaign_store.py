"""Owner-scoped campaign snapshots and the durable bridge to game records.

An encounter is frozen before match launch. The room is the join key even
when a browser disconnects between the game insert and its HTTP response.
Only the server's completed game index can attach a result to that room.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import sqlite3

from .store_errors import StoreConflict

RULES = "frontier-duel-v1"
SCHEMA = 1


def initialize_campaign(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS campaign_saves (
            campaign_id TEXT PRIMARY KEY,
            owner TEXT NOT NULL REFERENCES guest_sessions(guest_id),
            current INTEGER NOT NULL CHECK(current IN (0,1)),
            revision INTEGER NOT NULL CHECK(revision > 0),
            schema_version INTEGER NOT NULL,
            content_version TEXT NOT NULL,
            catalog_hash TEXT NOT NULL,
            progress TEXT NOT NULL,
            current_room TEXT REFERENCES rooms(room_id),
            updated_at TEXT NOT NULL
        )
    """)
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS campaign_current ON campaign_saves(owner) WHERE current=1")
    db.execute("""
        CREATE TABLE IF NOT EXISTS campaign_encounters (
            room_id TEXT PRIMARY KEY REFERENCES rooms(room_id),
            campaign_id TEXT NOT NULL REFERENCES campaign_saves(campaign_id),
            encounter_id TEXT NOT NULL,
            rules TEXT NOT NULL,
            catalog_hash TEXT NOT NULL,
            specification TEXT NOT NULL,
            result_id TEXT UNIQUE,
            outcome TEXT CHECK(outcome IN ('win','loss','surrender','draw')),
            settled_at TEXT,
            retired_at TEXT,
            created_at TEXT NOT NULL
        )
    """)
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS campaign_open_encounter
                  ON campaign_encounters(campaign_id)
                  WHERE retired_at IS NULL AND settled_at IS NULL""")


@dataclass
class Save:
    campaign_id: str | None = None
    revision: int = 0
    state: dict | None = None
    content_version: str | None = None
    catalog_hash: str | None = None
    room: str | None = None
    game: str | None = None
    game_status: str | None = None
    result: str | None = None
    outcome: str | None = None
    rules: str | None = None

    def check(self, campaign_id, revision):
        if self.campaign_id != campaign_id or self.revision != revision:
            raise StoreConflict("This campaign has changed. Refresh to see the current choice.")


def _read(db, owner):
    row = db.execute("""
        SELECT s.*, g.game_id, g.status, e.result_id, e.outcome, e.rules, e.encounter_id, e.specification
        FROM campaign_saves s
        LEFT JOIN campaign_encounters e ON e.room_id=s.current_room AND e.campaign_id=s.campaign_id
        LEFT JOIN games g ON g.room_id=e.room_id
        WHERE s.owner=? AND s.current=1
    """, (owner,)).fetchone()
    if row is None:
        return Save()
    if row["schema_version"] != SCHEMA:
        raise StoreConflict("Your chapter requires a compatible version. The original save is preserved.")
    state = json.loads(row["progress"])
    active = state.get("active")
    if (bool(active) != bool(row["current_room"]) or active and
            (active["id"] != row["encounter_id"] or active != json.loads(row["specification"]))):
        raise StoreConflict("This chapter needs to recover its encounter record.")
    return Save(row["campaign_id"], row["revision"], state, row["content_version"], row["catalog_hash"],
                row["current_room"], row["game_id"], row["status"], row["result_id"], row["outcome"], row["rules"])


def read(store, owner, token):
    from .store import require_session

    with store._connection() as db:
        db.execute("BEGIN")
        require_session(db, owner, token)
        return _read(db, owner)


def encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


@contextmanager
def transaction(store, owner, token, expected):
    """Recheck both authentication and the observed version inside BEGIN IMMEDIATE."""
    from .store import require_session, utc_now

    with store._connection(write=True) as db:
        require_session(db, owner, token)
        saved = _read(db, owner)
        saved.check(expected.campaign_id, expected.revision)
        if (saved.room, saved.game, saved.game_status, saved.result) != (
                expected.room, expected.game, expected.game_status, expected.result):
            raise StoreConflict("The duel changed. Return to the map for its current result.")
        now = utc_now()
        yield db, saved, now
        if saved.campaign_id != expected.campaign_id:
            if expected.room:
                raise StoreConflict("Finish your committed encounter before starting another adventure.")
            db.execute("UPDATE campaign_saves SET current=0 WHERE owner=? AND current=1", (owner,))
            db.execute("""
                INSERT INTO campaign_saves(campaign_id,owner,current,revision,schema_version,
                    content_version,catalog_hash,progress,updated_at) VALUES (?,?,1,1,?,?,?,?,?)
            """, (saved.campaign_id, owner, SCHEMA, saved.content_version, saved.catalog_hash, encode(saved.state), now))
        else:
            db.execute("""
                UPDATE campaign_saves SET progress=?, revision=revision+1, current_room=?, catalog_hash=?, updated_at=?
                WHERE owner=? AND campaign_id=? AND current=1
            """, (encode(saved.state), saved.room, saved.catalog_hash, now, owner, saved.campaign_id))


def terminal_result(db, game_id, revision, state):
    """Called after durable journal write, in the same transaction as marking the match complete."""
    row = db.execute("""
        SELECT e.room_id FROM campaign_encounters e JOIN games g ON g.room_id=e.room_id
        WHERE g.game_id=? AND g.state_revision=? AND g.status='complete'
          AND e.retired_at IS NULL AND e.result_id IS NULL
    """, (game_id, revision)).fetchone()
    if row is None:
        return
    if (not state.game_over or state.game_id != game_id or state.revision != revision
            or not state.draw and state.winner not in ("A", "B")):
        raise StoreConflict("The campaign needs a verifiable terminal result.")
    if state.draw:
        outcome = "draw"
    elif state.winner == "A":
        outcome = "win"
    elif any(e.code == "player.eliminated" and e.actor == "A" and e.details.get("reason") == "conceded"
             for e in reversed(state.events)):
        outcome = "surrender"
    else:
        outcome = "loss"
    db.execute("UPDATE campaign_encounters SET result_id=?,outcome=? WHERE room_id=?",
               (f"{game_id}/{revision}", outcome, row["room_id"]))


def settle(store, owner, token, expected, content):
    from .campaign_state import settle_encounter

    with transaction(store, owner, token, expected) as (db, saved, now):
        if not saved.result or not saved.outcome or saved.game_status != "complete":
            raise StoreConflict("The completed match is still being recorded.")
        active = saved.state["active"]
        settle_encounter(saved.state, content, active["id"], saved.result, saved.outcome)
        marked = db.execute("""
            UPDATE campaign_encounters SET settled_at=?
            WHERE room_id=? AND campaign_id=? AND result_id=? AND settled_at IS NULL AND retired_at IS NULL
        """, (now, saved.room, saved.campaign_id, saved.result))
        if marked.rowcount != 1:
            raise StoreConflict("That encounter has already settled.")
        saved.room = None
