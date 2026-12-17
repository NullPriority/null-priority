"""Per-game spectator sharing by the seat that owns the requested cards."""

from __future__ import annotations

from dataclasses import dataclass
import json
import sqlite3
from typing import TYPE_CHECKING, Literal, cast
from uuid import uuid4

from quorune.deck import DeckDefinition

from .lobby_lifecycle import is_room_banned, removal_token
from .spectator_admission import has_approved_spectator_admission, WatchDecision
from .spectator_delay import room_delay_seconds

if TYPE_CHECKING:
    from .store import ServerStore


ShareScope = Literal["hand", "deck"]
ShareSeat = Literal["A", "B", "C", "D"]


class SpectatorShareError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class _SeatOccupant:
    guest_id: str
    token: str


@dataclass(frozen=True, slots=True)
class SpectatorShareGrant:
    id: str
    game_id: str
    viewer_id: str
    viewer_joined_at: str
    seat: str
    occupant: _SeatOccupant
    scope: ShareScope


def initialize_spectator_share(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS game_spectator_shares (
            game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
            viewer_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            viewer_joined_at TEXT NOT NULL,
            seat TEXT NOT NULL CHECK (seat IN ('A', 'B', 'C', 'D')),
            occupant_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            occupant_token TEXT NOT NULL,
            scope TEXT NOT NULL CHECK (scope IN ('hand', 'deck')),
            id TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'declined', 'revoked')),
            PRIMARY KEY (game_id, viewer_id, seat, scope),
            CHECK (viewer_id != occupant_id)
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS game_spectator_shares_occupant ON game_spectator_shares(game_id, occupant_id)
    """)


def clear_game_spectator_shares(connection: sqlite3.Connection, game_id: str, guest_id: str) -> None:
    connection.execute("""
        DELETE FROM game_spectator_shares WHERE game_id = ? AND (viewer_id = ? OR occupant_id = ?)
    """, (game_id, guest_id, guest_id))


def _game(connection: sqlite3.Connection, game_id: str) -> sqlite3.Row:
    game = connection.execute("""
        SELECT room.room_id, room.owner_guest_id, room.visibility
        FROM games game JOIN rooms room ON room.room_id = game.room_id
        WHERE game.game_id = ? AND game.status IN ('active', 'paused') AND room.status != 'closed'
    """, (game_id,)).fetchone()
    if game is None:
        raise SpectatorShareError(404, "This match is unavailable for spectator sharing.")
    return game


def _watcher(connection: sqlite3.Connection, game: sqlite3.Row, guest_id: str) -> str | None:
    room_id = game["room_id"]
    member = connection.execute("""
        SELECT member.joined_at FROM room_members member
        JOIN guest_sessions guest ON guest.guest_id = member.guest_id AND guest.revoked_at IS NULL
        WHERE member.room_id = ? AND member.guest_id = ? AND member.spectator = 1
          AND NOT EXISTS (SELECT 1 FROM room_seats seat WHERE seat.room_id = member.room_id AND seat.guest_id = member.guest_id)
    """, (room_id, guest_id)).fetchone()
    if member is None or is_room_banned(connection, room_id, guest_id):
        return None
    if game["visibility"] == "public" and game["owner_guest_id"] != guest_id and room_delay_seconds(connection, room_id):
        return None
    if game["visibility"] != "public" and game["owner_guest_id"] != guest_id:
        if not has_approved_spectator_admission(connection, room_id, guest_id):
            return None
    return str(member["joined_at"])


def _require_watcher(connection: sqlite3.Connection, game: sqlite3.Row, guest_id: str) -> str:
    membership = _watcher(connection, game, guest_id)
    if membership is None:
        raise SpectatorShareError(403, "Only current spectators can request or view shared cards.")
    return membership


def _occupants(connection: sqlite3.Connection, room_id: str) -> dict[str, _SeatOccupant]:
    rows = connection.execute("""
        SELECT seat.seat, seat.guest_id, member.joined_at, admission.seat_token
        FROM room_seats seat
        JOIN room_members member ON member.room_id = seat.room_id AND member.guest_id = seat.guest_id
          AND member.spectator = 0
        JOIN guest_sessions guest ON guest.guest_id = seat.guest_id AND guest.revoked_at IS NULL
        LEFT JOIN room_guest_admission admission ON admission.room_id = seat.room_id AND admission.guest_id = seat.guest_id
        WHERE seat.room_id = ? AND admission.decision IS NOT 'ban'
          AND NOT EXISTS (SELECT 1 FROM room_codex_seats bot WHERE bot.room_id = seat.room_id AND bot.seat = seat.seat)
        ORDER BY seat.seat
    """, (room_id,))
    return {
        row["seat"]: _SeatOccupant(
            row["guest_id"], removal_token(room_id, row["guest_id"], row["joined_at"], row["seat_token"]),
        )
        for row in rows
    }


def _matches_occupant(row: sqlite3.Row, occupant: _SeatOccupant | None) -> bool:
    return occupant == _SeatOccupant(row["occupant_id"], row["occupant_token"])


def request_spectator_share(
    store: ServerStore, game_id: str, viewer_id: str, seat: ShareSeat, scope: ShareScope,
) -> dict[str, str]:
    with store._connection(write=True) as connection:
        game = _game(connection, game_id)
        membership = _require_watcher(connection, game, viewer_id)
        occupant = _occupants(connection, game["room_id"]).get(seat)
        if occupant is None:
            raise SpectatorShareError(404, "That seat is unavailable for spectator sharing.")
        row = connection.execute("""
            SELECT id, status, viewer_joined_at, occupant_id, occupant_token
            FROM game_spectator_shares WHERE game_id = ? AND viewer_id = ? AND seat = ? AND scope = ?
        """, (game_id, viewer_id, seat, scope)).fetchone()
        if row is not None and row["viewer_joined_at"] == membership and _matches_occupant(row, occupant):
            return {"id": row["id"], "status": row["status"]}
        request_id = uuid4().hex
        connection.execute("""
            INSERT INTO game_spectator_shares
                (game_id, viewer_id, viewer_joined_at, seat, occupant_id, occupant_token, scope, id, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            ON CONFLICT(game_id, viewer_id, seat, scope) DO UPDATE SET
                viewer_joined_at = excluded.viewer_joined_at, occupant_id = excluded.occupant_id,
                occupant_token = excluded.occupant_token, id = excluded.id, status = 'pending'
        """, (game_id, viewer_id, membership, seat, occupant.guest_id, occupant.token, scope, request_id))
    return {"id": request_id, "status": "pending"}


def viewer_spectator_shares(store: ServerStore, game_id: str, viewer_id: str) -> list[dict]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        game = _game(connection, game_id)
        membership = _require_watcher(connection, game, viewer_id)
        occupants = _occupants(connection, game["room_id"])
        seats: dict[str, dict] = {seat: {"seat": seat} for seat in occupants}
        rows = connection.execute("""
            SELECT seat, scope, id, status, occupant_id, occupant_token FROM game_spectator_shares
            WHERE game_id = ? AND viewer_id = ? AND viewer_joined_at = ?
        """, (game_id, viewer_id, membership))
        for row in rows:
            if _matches_occupant(row, occupants.get(row["seat"])):
                seats[row["seat"]][row["scope"]] = {"id": row["id"], "status": row["status"]}
    return list(seats.values())


def owner_spectator_shares(store: ServerStore, game_id: str, owner_id: str) -> list[dict]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        game = _game(connection, game_id)
        occupants = _occupants(connection, game["room_id"])
        if not any(occupant.guest_id == owner_id for occupant in occupants.values()):
            raise SpectatorShareError(403, "Only a seated player can review their own sharing requests.")
        rows = connection.execute("""
            SELECT share.*, CASE WHEN guest.is_system_account THEN 'Viewer' ELSE guest.display_name END AS display_name
            FROM game_spectator_shares share
            JOIN guest_sessions guest ON guest.guest_id = share.viewer_id
            WHERE share.game_id = ? AND share.occupant_id = ? AND share.status IN ('pending', 'approved')
            ORDER BY share.status DESC, guest.display_name COLLATE NOCASE, share.scope, share.id
        """, (game_id, owner_id)).fetchall()
        return [
            {field: row[field] for field in ("id", "display_name", "scope", "status")}
            for row in rows if _matches_occupant(row, occupants.get(row["seat"]))
            and _watcher(connection, game, row["viewer_id"]) == row["viewer_joined_at"]
        ]


def decide_spectator_share(
    store: ServerStore, game_id: str, owner_id: str, request_id: str, decision: WatchDecision,
) -> str:
    with store._connection(write=True) as connection:
        game = _game(connection, game_id)
        row = connection.execute("""
            SELECT * FROM game_spectator_shares WHERE game_id = ? AND id = ?
        """, (game_id, request_id)).fetchone()
        if row is None:
            raise SpectatorShareError(404, "Sharing request not found.")
        occupant = _occupants(connection, game["room_id"]).get(row["seat"])
        if row["occupant_id"] != owner_id or not _matches_occupant(row, occupant):
            raise SpectatorShareError(403, "Only the requested seat occupant can decide this request.")
        if decision != "revoke" and _watcher(connection, game, row["viewer_id"]) != row["viewer_joined_at"]:
            raise SpectatorShareError(409, "The requesting spectator has left the table.")
        previous, next_status = {
            "approve": ("pending", "approved"), "decline": ("pending", "declined"), "revoke": ("approved", "revoked"),
        }[decision]
        if row["status"] not in (previous, next_status):
            raise SpectatorShareError(409, "That sharing request cannot be changed.")
        connection.execute("UPDATE game_spectator_shares SET status = ? WHERE id = ?", (next_status, request_id))
    return next_status


def _current_grant(
    connection: sqlite3.Connection, game_id: str, viewer_id: str, request_id: str,
) -> SpectatorShareGrant:
    game = _game(connection, game_id)
    member = _require_watcher(connection, game, viewer_id)
    row = connection.execute("""
        SELECT seat, scope, occupant_id, occupant_token FROM game_spectator_shares
        WHERE game_id = ? AND viewer_id = ? AND id = ? AND viewer_joined_at = ? AND status = 'approved'
    """, (game_id, viewer_id, request_id, member)).fetchone()
    if row is None or not _matches_occupant(row, _occupants(connection, game["room_id"]).get(row["seat"])):
        raise SpectatorShareError(403, "That hand or deck is no longer shared with you.")
    return SpectatorShareGrant(
        request_id, game_id, viewer_id, member, row["seat"],
        _SeatOccupant(row["occupant_id"], row["occupant_token"]), cast(ShareScope, row["scope"]),
    )


def current_spectator_share(store: ServerStore, game_id: str, viewer_id: str, request_id: str) -> SpectatorShareGrant:
    with store._connection() as connection:
        connection.execute("BEGIN")
        return _current_grant(connection, game_id, viewer_id, request_id)


def read_shared_submitted_deck(store: ServerStore, grant: SpectatorShareGrant) -> DeckDefinition:
    with store._connection() as connection:
        connection.execute("BEGIN")
        if grant.scope != "deck" or grant != _current_grant(connection, grant.game_id, grant.viewer_id, grant.id):
            raise SpectatorShareError(403, "That deck is no longer shared with you.")
        deck = connection.execute("""
            SELECT decks.definition_json FROM games game
            JOIN room_seats seat ON seat.room_id = game.room_id AND seat.seat = ?
            JOIN decks ON decks.deck_id = seat.deck_id AND decks.owner_guest_id = seat.guest_id
            WHERE game.game_id = ? AND seat.guest_id = ?
        """, (grant.seat, grant.game_id, grant.occupant.guest_id)).fetchone()
        if deck is None:
            raise SpectatorShareError(404, "This submitted deck is unavailable.")
    return DeckDefinition.from_dict(json.loads(deck["definition_json"]))
