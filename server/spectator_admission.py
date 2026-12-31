"""Spectator eligibility and host approval for invite-only games."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from .store_errors import StoreForbidden
from .lobby_lifecycle import BANNED_MESSAGE, is_room_banned, lobby_time
from .personal_seats import delegated_seat, personal_seats

if TYPE_CHECKING:
    from .store import ServerStore


WatchDecision = Literal["approve", "decline", "revoke"]


class SpectatorAdmissionError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def initialize_spectator_admission(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS game_spectator_requests (
            game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
            guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            request_id TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'declined', 'revoked')),
            member_joined_at TEXT,
            PRIMARY KEY(game_id, guest_id),
            CHECK ((status = 'approved') = (member_joined_at IS NOT NULL))
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS game_spectator_requests_guest ON game_spectator_requests(guest_id, game_id)
    """)


_WATCHABLE_PRIVATE_GAME = """
    room.visibility = 'invite' AND room.status != 'closed'
    AND game.status IN ('active', 'paused', 'complete')
    AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = room.room_id)
"""
_AVAILABLE_WATCHER = """
    guest.revoked_at IS NULL
    AND NOT EXISTS (
        SELECT 1 FROM room_seats seat WHERE seat.room_id = room.room_id AND seat.guest_id = guest.guest_id
    )
    AND NOT EXISTS (
        SELECT 1 FROM room_guest_admission admission
        WHERE admission.room_id = room.room_id AND admission.guest_id = guest.guest_id AND admission.decision = 'ban'
    )
"""
_REQUESTS = """
    FROM game_spectator_requests watch
    JOIN games game ON game.game_id = watch.game_id
    JOIN rooms room ON room.room_id = game.room_id
    JOIN guest_sessions guest ON guest.guest_id = watch.guest_id
    LEFT JOIN room_members member ON member.room_id = room.room_id AND member.guest_id = watch.guest_id
      AND watch.status = 'approved' AND member.spectator = 1 AND member.joined_at = watch.member_joined_at
    WHERE """ + _WATCHABLE_PRIVATE_GAME + " AND " + _AVAILABLE_WATCHER


def has_approved_spectator_admission(connection: sqlite3.Connection, room_id: str, guest_id: str) -> bool:
    return connection.execute(
        "SELECT 1 " + _REQUESTS
        + " AND room.room_id = ? AND watch.guest_id = ? AND member.guest_id IS NOT NULL",
        (room_id, guest_id),
    ).fetchone() is not None


def approved_spectator_games(connection: sqlite3.Connection, guest_id: str | None) -> set[str]:
    if guest_id is None:
        return set()
    rows = connection.execute(
        "SELECT watch.game_id " + _REQUESTS + " AND watch.guest_id = ? AND member.guest_id IS NOT NULL",
        (guest_id,),
    )
    return {str(row["game_id"]) for row in rows} | {
        p.game_id for p in personal_seats(connection, owner=guest_id, include_closed=True)
        if p.replaced and p.game_id
    }


def public_watch_target(connection: sqlite3.Connection, game_id: str, guest_id: str) -> sqlite3.Row:
    """Check the same public watch admission rule before discovery or enrollment."""
    from .store import StoreForbidden, StoreNotFound

    target = connection.execute("""
        SELECT g.room_id, g.status, g.state_revision FROM games g JOIN rooms r ON r.room_id = g.room_id
        LEFT JOIN room_spectator_delay delay ON delay.room_id = r.room_id
        LEFT JOIN spectator_delay_terminal_release release
            ON release.game_id = g.game_id AND release.state_revision = g.state_revision
        WHERE g.game_id = ? AND r.visibility = 'public'
              AND (g.status IN ('active', 'paused', 'complete') OR (delay.room_id IS NOT NULL AND release.game_id IS NULL))
    """, (game_id,)).fetchone()
    if target is None:
        raise StoreNotFound("Public game not found")
    if is_room_banned(connection, str(target["room_id"]), guest_id):
        raise StoreForbidden(BANNED_MESSAGE)
    return target


def _private_game(connection: sqlite3.Connection, game_id: str) -> sqlite3.Row:
    row = connection.execute(
        "SELECT room.room_id, room.owner_guest_id FROM games game JOIN rooms room ON room.room_id = game.room_id "
        "WHERE game.game_id = ? AND " + _WATCHABLE_PRIVATE_GAME,
        (game_id,),
    ).fetchone()
    if row is None:
        raise SpectatorAdmissionError(404, "Invite-only game not found.")
    return row


def _require_host(game: sqlite3.Row, guest_id: str) -> None:
    if game["owner_guest_id"] != guest_id:
        raise SpectatorAdmissionError(403, "Only the game host can review spectator requests.")


def _require_viewer(connection: sqlite3.Connection, game: sqlite3.Row, guest_id: str) -> None:
    room_id = game["room_id"]
    if is_room_banned(connection, room_id, guest_id):
        raise SpectatorAdmissionError(403, BANNED_MESSAGE)
    if game["owner_guest_id"] == guest_id or delegated_seat(connection, room_id, guest_id) or connection.execute("""
        SELECT 1 FROM room_seats WHERE room_id = :room_id AND guest_id = :guest_id
        UNION ALL
        SELECT 1 FROM room_members WHERE room_id = :room_id AND guest_id = :guest_id AND spectator = 0
    """, {"room_id": room_id, "guest_id": guest_id}).fetchone() is not None:
        raise SpectatorAdmissionError(409, "You already have access to this game.")


def request_spectator_admission(store: ServerStore, game_id: str, guest_id: str) -> str:
    with store._connection(write=True) as connection:
        game = _private_game(connection, game_id)
        _require_viewer(connection, game, guest_id)
        row = connection.execute("""
            SELECT status FROM game_spectator_requests WHERE game_id = ? AND guest_id = ?
        """, (game_id, guest_id)).fetchone()
        if row is None:
            connection.execute("""
                INSERT INTO game_spectator_requests (game_id, guest_id, request_id, status)
                VALUES (?, ?, ?, 'pending')
            """, (game_id, guest_id, uuid4().hex))
            return "pending"
        status = row["status"]
        if status == "approved" and not has_approved_spectator_admission(connection, game["room_id"], guest_id):
            return "revoked"
        return str(status)


def viewer_spectator_requests(store: ServerStore, guest_id: str) -> list[dict[str, str]]:
    with store._connection() as connection:
        rows = connection.execute(
            "SELECT watch.game_id, CASE WHEN watch.status = 'approved' AND member.guest_id IS NULL "
            "THEN 'revoked' ELSE watch.status END AS status " + _REQUESTS + " AND watch.guest_id = ?",
            (guest_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def host_spectator_requests(store: ServerStore, game_id: str, host_id: str) -> list[dict[str, str]]:
    with store._connection() as connection:
        _require_host(_private_game(connection, game_id), host_id)
        rows = connection.execute(
            "SELECT watch.request_id AS id, CASE WHEN guest.is_system_account THEN 'Viewer' ELSE guest.display_name END AS display_name, watch.status " + _REQUESTS
            + " AND watch.game_id = ? AND (watch.status = 'pending' OR member.guest_id IS NOT NULL) "
            "ORDER BY watch.status DESC, guest.display_name COLLATE NOCASE, watch.request_id",
            (game_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def decide_spectator_admission(
    store: ServerStore, game_id: str, host_id: str, request_id: str, decision: WatchDecision,
) -> tuple[str, bool]:
    with store._connection(write=True) as connection:
        game = _private_game(connection, game_id)
        _require_host(game, host_id)
        row = connection.execute("""
            SELECT watch.guest_id, watch.status, watch.member_joined_at
            FROM game_spectator_requests watch JOIN guest_sessions guest ON guest.guest_id = watch.guest_id
            WHERE watch.game_id = ? AND watch.request_id = ? AND guest.revoked_at IS NULL
        """, (game_id, request_id)).fetchone()
        if row is None:
            raise SpectatorAdmissionError(404, "Spectator request not found.")
        viewer_id, status, membership = row["guest_id"], row["status"], row["member_joined_at"]
        room_id = game["room_id"]
        if decision == "revoke":
            if status == "revoked":
                return "revoked", False
            if status != "approved":
                raise SpectatorAdmissionError(409, "This spectator request has no approval to revoke.")
            connection.execute("""
                DELETE FROM room_members WHERE room_id = ? AND guest_id = ? AND spectator = 1 AND joined_at = ?
            """, (room_id, viewer_id, membership))
            next_status, membership = "revoked", None
        else:
            _require_viewer(connection, game, viewer_id)
            next_status = "approved" if decision == "approve" else "declined"
            if status == next_status:
                if status == "approved" and not has_approved_spectator_admission(connection, room_id, viewer_id):
                    raise SpectatorAdmissionError(409, "This watch approval is no longer active.")
                return next_status, False
            if status != "pending":
                raise SpectatorAdmissionError(409, "This spectator request has already been resolved.")
            if decision == "approve":
                membership = lobby_time().isoformat()
                connection.execute("""
                    INSERT INTO room_members (room_id, guest_id, spectator, joined_at) VALUES (?, ?, 1, ?)
                    ON CONFLICT(room_id, guest_id) DO UPDATE SET joined_at = excluded.joined_at
                    WHERE room_members.spectator = 1
                """, (room_id, viewer_id, membership))
        connection.execute("""
            UPDATE game_spectator_requests SET status = ?, member_joined_at = ? WHERE request_id = ?
        """, (next_status, membership, request_id))
    return next_status, decision == "revoke"


def require_spectator_access(
    connection: sqlite3.Connection, room: sqlite3.Row, guest_id: str, spectator: bool,
) -> None:
    if spectator and room["visibility"] != "public" and room["owner_guest_id"] != guest_id:
        if not (delegated_seat(connection, room["room_id"], guest_id)
                or has_approved_spectator_admission(connection, room["room_id"], guest_id)):
            raise StoreForbidden("Guest cannot access this game")
