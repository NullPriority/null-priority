"""Control-plane storage for a player's private decision bookmarks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import sqlite3
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from quorune.decision_bookmark_boundary import DecisionBookmarkBoundary, DecisionBookmarkConflict, DecisionBookmarkDenied

from .lobby_lifecycle import removal_token

if TYPE_CHECKING:
    from .store import ServerStore


@dataclass(frozen=True, slots=True)
class BookmarkSeat:
    room_id: str
    seat: str
    incarnation: str


def initialize_decision_bookmarks(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS decision_bookmarks (
            id TEXT PRIMARY KEY,
            guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
            seat TEXT NOT NULL CHECK (seat IN ('A', 'B', 'C', 'D')),
            decision_id TEXT NOT NULL,
            state_revision INTEGER NOT NULL CHECK (state_revision >= 0),
            command_count INTEGER NOT NULL CHECK (command_count >= 0),
            event_sequence INTEGER NOT NULL CHECK (event_sequence >= 0),
            label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 80),
            created_at TEXT NOT NULL,
            UNIQUE (guest_id, game_id, decision_id, state_revision)
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS decision_bookmarks_recent ON decision_bookmarks(guest_id, created_at DESC, id DESC)
    """)


def _bookmark_seat(connection: sqlite3.Connection, game_id: str, guest_id: str) -> BookmarkSeat:
    row = connection.execute("""
        SELECT game.room_id, game.status, seat.seat, member.joined_at, admission.seat_token
        FROM games game JOIN room_seats seat ON seat.room_id = game.room_id AND seat.guest_id = ?
        JOIN room_members member ON member.room_id = game.room_id AND member.guest_id = seat.guest_id
          AND member.spectator = 0
        LEFT JOIN room_guest_admission admission ON admission.room_id = game.room_id AND admission.guest_id = seat.guest_id
        WHERE game.game_id = ? AND admission.decision IS NOT 'ban'
    """, (guest_id, game_id)).fetchone()
    if row is None:
        raise DecisionBookmarkDenied("Only seated players can bookmark a decision.")
    if row["status"] != "active":
        raise DecisionBookmarkConflict("This game has no active decision to bookmark.")
    return BookmarkSeat(
        row["room_id"], row["seat"], removal_token(row["room_id"], guest_id, row["joined_at"], row["seat_token"]),
    )


def current_bookmark_seat(store: ServerStore, game_id: str, guest_id: str) -> BookmarkSeat:
    with store._connection() as connection:
        return _bookmark_seat(connection, game_id, guest_id)


_VISIBLE_BOOKMARK_FIELDS = """
    id, game_id, seat, decision_id, state_revision, command_count, event_sequence, label, created_at
"""


def save_decision_bookmark(
    store: ServerStore, guest_id: str, credential_hash: str,
    seat: BookmarkSeat, boundary: DecisionBookmarkBoundary, label: str,
) -> dict[str, Any]:
    from .store import _active_session

    with store._connection(write=True) as connection:
        if _active_session(connection, credential_hash)["guest_id"] != guest_id:
            raise DecisionBookmarkDenied("The bookmarking session changed.")
        current = _bookmark_seat(connection, boundary.game_id, guest_id)
        if current != seat or boundary.seat != seat.seat:
            raise DecisionBookmarkDenied("Your seat changed while the bookmark was being saved.")
        connection.execute("""
            INSERT INTO decision_bookmarks(
                id, guest_id, game_id, seat, decision_id, state_revision, command_count, event_sequence, label, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (guest_id, game_id, decision_id, state_revision) DO NOTHING
        """, (
            uuid4().hex, guest_id, boundary.game_id, boundary.seat, boundary.decision_id,
            boundary.state_revision, boundary.command_count, boundary.event_sequence, label,
            datetime.now(timezone.utc).isoformat(),
        ))
        row = connection.execute(
            "SELECT " + _VISIBLE_BOOKMARK_FIELDS + " FROM decision_bookmarks "
            "WHERE guest_id = ? AND game_id = ? AND decision_id = ? AND state_revision = ?",
            (guest_id, boundary.game_id, boundary.decision_id, boundary.state_revision),
        ).fetchone()
        return dict(row)


def recent_decision_bookmarks(store: ServerStore, guest_id: str) -> list[dict[str, Any]]:
    with store._connection() as connection:
        rows = connection.execute(
            "SELECT " + _VISIBLE_BOOKMARK_FIELDS + " FROM decision_bookmarks "
            "WHERE guest_id = ? ORDER BY created_at DESC, id DESC LIMIT 24", (guest_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def decision_bookmarks_for_game(store: ServerStore, guest_id: str, game_id: str) -> list[dict[str, Any]]:
    with store._connection() as connection:
        rows = connection.execute(
            "SELECT " + _VISIBLE_BOOKMARK_FIELDS + " FROM decision_bookmarks "
            "WHERE guest_id = ? AND game_id = ? ORDER BY created_at DESC, id DESC", (guest_id, game_id),
        ).fetchall()
    return [dict(row) for row in rows]
