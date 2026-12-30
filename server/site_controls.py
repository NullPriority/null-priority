"""Shared admission state. All writes run inside the store's immediate transaction."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import sqlite3
from time import time

from .store_errors import StoreConflict


# The default also seeds existing installations when the column is added.
MATCH_LIMIT = 20
DEFAULT_IDLE_MINUTES = 60
MAX_IDLE_MINUTES = 7 * 24 * 60
MAX_MATCH_LIMIT = 2_147_483_647
_OCCUPIED = "FROM games WHERE status IN ('active', 'paused')"


class CreationLimit(Exception):
    def __init__(self, seconds: int):
        self.seconds = seconds
        super().__init__(f"Too many requests. Try again in {seconds} seconds.")


def initialize(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS site_controls (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        closed INTEGER NOT NULL DEFAULT 0, frozen INTEGER NOT NULL DEFAULT 0)""")
    if not any(row[1] == "match_limit" for row in db.execute("PRAGMA table_info(site_controls)")):
        db.execute(f"""ALTER TABLE site_controls ADD COLUMN match_limit INTEGER NOT NULL
            DEFAULT {MATCH_LIMIT} CHECK(typeof(match_limit) = 'integer'
            AND match_limit BETWEEN 1 AND {MAX_MATCH_LIMIT})""")
    db.execute("INSERT OR IGNORE INTO site_controls(singleton) VALUES(1)")
    db.execute("""CREATE TABLE IF NOT EXISTS release_handoff (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), expires_at INTEGER NOT NULL)""")
    db.execute(f"""CREATE TABLE IF NOT EXISTS idle_policy (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        activated_at TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 0 CHECK(typeof(revision)='integer' AND revision>=0),
        lobby_idle_minutes INTEGER NOT NULL DEFAULT {DEFAULT_IDLE_MINUTES}
            CHECK(typeof(lobby_idle_minutes)='integer' AND lobby_idle_minutes BETWEEN 1 AND {MAX_IDLE_MINUTES}),
        game_idle_minutes INTEGER NOT NULL DEFAULT {DEFAULT_IDLE_MINUTES}
            CHECK(typeof(game_idle_minutes)='integer' AND game_idle_minutes BETWEEN 1 AND {MAX_IDLE_MINUTES}))""")
    db.execute("INSERT OR IGNORE INTO idle_policy(singleton, activated_at) VALUES(1, ?)",
               (datetime.now(timezone.utc).isoformat(),))
    db.execute("CREATE TABLE IF NOT EXISTS creation_events (kind TEXT, owner TEXT, at REAL)")


def controls(db: sqlite3.Connection) -> dict[str, bool]:
    closed, frozen = db.execute("SELECT closed, frozen FROM site_controls WHERE singleton=1").fetchone()
    return {"closed": bool(closed), "frozen": bool(frozen)}


def idle_configuration(db: sqlite3.Connection) -> dict[str, int] | None:
    # Managed processes cannot migrate the previous release's database on first use.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='idle_policy'").fetchone():
        return None
    row = db.execute("SELECT lobby_idle_minutes, game_idle_minutes, revision FROM idle_policy WHERE singleton=1")
    row.row_factory = sqlite3.Row
    return dict(row.fetchone())


def handoff_pending(db: sqlite3.Connection) -> bool:
    return db.execute("SELECT 1 FROM release_handoff WHERE expires_at > unixepoch()").fetchone() is not None


def require_open(db: sqlite3.Connection) -> None:
    if handoff_pending(db):
        raise StoreConflict("Server update in progress. Your lobby is saved. Start will return automatically.")
    state = controls(db)
    if state["closed"] or state["frozen"]:
        raise StoreConflict("New matches are temporarily disabled by the administrator.")


def require_resumable(db: sqlite3.Connection) -> None:
    if controls(db)["frozen"]:
        raise StoreConflict("Matches are paused by the administrator. Please wait until the hold is lifted.")


def reserve(db: sqlite3.Connection, kind: str, owner: str = "") -> None:
    # Only successful creations consume slots. No network addresses or cookies are retained.
    now = time()
    db.execute("DELETE FROM creation_events WHERE at <= ?", (now - 60,))
    rows = db.execute("SELECT owner, at FROM creation_events WHERE kind=? ORDER BY at", (kind,)).fetchall()
    limits = [(rows, 30 if kind == "account" else 60)]
    if owner:
        limits.append(([row for row in rows if row[0] == owner], 8))
    for events, limit in limits:
        if len(events) >= limit:
            raise CreationLimit(max(1, math.ceil(events[-limit][1] + 60 - now)))
    db.execute("INSERT INTO creation_events VALUES(?,?,?)", (kind, owner, now))


def match_limit(db: sqlite3.Connection) -> int | None:
    # Managed workers skip initialization. An older store must remain readable
    # without changing its schema while a release is serving games.
    cursor = db.execute("SELECT * FROM site_controls WHERE singleton=1")
    cursor.row_factory = sqlite3.Row
    row = cursor.fetchone()
    return row["match_limit"] if "match_limit" in row.keys() else None


def occupied_slots(db: sqlite3.Connection) -> int:
    # Dashboard activity excludes practice. Admission includes every occupied slot.
    return db.execute(f"SELECT COUNT(*) {_OCCUPIED}").fetchone()[0]


def require_match_capacity(connection: sqlite3.Connection) -> None:
    require_open(connection)
    # Paused games retain their slot so resuming can never oversubscribe the server.
    limit = match_limit(connection) or MATCH_LIMIT
    full = connection.execute(
        f"SELECT 1 {_OCCUPIED} LIMIT 1 OFFSET ?", (limit - 1,),
    ).fetchone()
    if full:
        capacity = "The only match slot is" if limit == 1 else f"All {limit} match slots are"
        raise StoreConflict(
            f"{capacity} in use. Try again when a slot opens."
        )
