from __future__ import annotations

"""Room lifecycle and membership persistence helpers extracted from ServerStore."""

import hmac
import secrets
import sqlite3
from typing import TYPE_CHECKING, Any
import uuid

from quorune import GameConfig

from . import site_controls
from .lobby_lifecycle import (
    BANNED_MESSAGE,
    LEASE_RENEWAL,
    can_request_seat,
    close_expired_lobbies,
    close_lobby,
    is_room_banned,
    lobby_is_active,
    lobby_time,
    open_lobby_lease,
    pending_join_requests,
    record_admitted,
    record_removed,
    record_voluntary_departure,
    refresh_lobby_lease,
    removal_token,
)
from .room_codex_backfill import claim_lobby_seat, has_backfills, seat_for_join
from .personal_seats import delegated_seat, personal_seats, reclaim
from .room_projection import project_room, room_projection_row, room_seat_rows
from .room_table_maps import write_table_map
from .spectator_admission import require_spectator_access
from .store_errors import RoomJoinNeedsApproval, StoreConflict, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .store import ServerStore


def insert_room(
    connection: sqlite3.Connection,
    owner_guest_id: str,
    *,
    seed: int,
    player_count: int,
    room_id: str | None = None,
    visibility: str = "public",
) -> tuple[str, str]:
    from . import store as _store

    if player_count not in {2, 4}:
        raise StoreConflict("A browser room must have capacity for 2 or 4 seats")
    if visibility not in {"invite", "public"}:
        raise StoreConflict("Choose an invite-only or public table")
    site_controls.require_match_capacity(connection)
    site_controls.reserve(connection, "lobby", owner_guest_id)
    room_id = room_id or uuid.uuid4().hex
    invite_code = secrets.token_urlsafe(18)
    now = _store.utc_now()
    profile = GameConfig().effective_profile(player_count)
    connection.execute(
        """
        INSERT INTO rooms(
            room_id, owner_guest_id, invite_code_hash, visibility,
            status, seat_count, format_profile, seed, created_at,
            updated_at
        ) VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)
        """,
        (
            room_id,
            owner_guest_id,
            _store.token_hash(invite_code),
            visibility,
            player_count,
            profile,
            seed,
            now,
            now,
        ),
    )
    connection.execute(
        """
        INSERT INTO room_members(room_id, guest_id, joined_at)
        VALUES (?, ?, ?)
        """,
        (room_id, owner_guest_id, now),
    )
    connection.executemany(
        "INSERT INTO room_seats(room_id, seat) VALUES (?, ?)",
        [(room_id, seat) for seat in _store.SEATS[:player_count]],
    )
    connection.execute(
        "UPDATE room_seats SET guest_id = ? WHERE room_id = ? AND seat = 'A'",
        (owner_guest_id, room_id),
    )
    open_lobby_lease(connection, room_id, lobby_time())
    return room_id, invite_code


def create_room(
    store: ServerStore, owner_guest_id: str, *, seed: int, player_count: int = 4, visibility: str = "public"
) -> tuple[dict[str, Any], str]:
    with store._connection(write=True) as connection:
        room_id, invite_code = store._insert_room(
            connection,
            owner_guest_id,
            seed=seed,
            player_count=player_count,
            visibility=visibility,
        )
    return store.room(room_id, owner_guest_id), invite_code


def replace_room(
    store: ServerStore,
    room_id: str,
    owner_guest_id: str,
    *,
    seed: int,
    player_count: int,
) -> tuple[dict[str, Any], str]:
    from . import store as _store

    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT owner_guest_id, status, visibility FROM rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if room["owner_guest_id"] != owner_guest_id:
            raise StoreForbidden("Only the room owner can replace the room")
        if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
            raise StoreConflict("Only an unstarted room can be replaced")
        connection.execute(
            "UPDATE room_seats SET deck_id = NULL, ready = 0 WHERE room_id = ?",
            (room_id,),
        )
        connection.execute(
            """
            UPDATE rooms
            SET status = 'closed', invite_code_hash = ?, updated_at = ?
            WHERE room_id = ?
            """,
            (_store.token_hash(secrets.token_urlsafe(32)), _store.utc_now(), room_id),
        )
        next_room_id, invite_code = store._insert_room(
            connection,
            owner_guest_id,
            seed=seed,
            player_count=player_count,
            visibility=str(room["visibility"]),
        )
    return store.room(next_room_id, owner_guest_id), invite_code


def join_room(
    store: ServerStore, guest_id: str, *, invite_code: str, seat: str
) -> dict[str, Any]:
    from . import store as _store

    seat = seat.upper()
    if seat not in _store.SEATS:
        raise StoreConflict("Seat must be A, B, C, or D")
    now = _store.utc_now()
    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT room_id, status FROM rooms WHERE invite_code_hash = ?",
            (_store.token_hash(invite_code),),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Invite code not found")
        room_id = str(room["room_id"])
        if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
            raise StoreConflict("Room is no longer open")
        if is_room_banned(connection, room_id, guest_id):
            raise StoreForbidden(BANNED_MESSAGE)
        if delegated_seat(connection, room_id, guest_id):
            raise StoreConflict("Reclaim your personal seat before joining another seat.")
        existing = connection.execute(
            "SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
        if existing is not None:
            if existing["seat"] != seat and not has_backfills(connection, room_id):
                raise StoreConflict("Guest already occupies another seat")
            seat = str(existing["seat"])
        else:
            target = seat_for_join(connection, room_id, seat)
            if target is None:
                if has_backfills(connection, room_id):
                    raise StoreConflict("This room has no open seats.")
                raise StoreNotFound("Seat not found")
            if not target["available"]:
                raise StoreConflict(f"Seat {seat} is occupied")
            seat = str(target["seat"])
        admitted = existing is not None or can_request_seat(connection, room_id, guest_id)
        if admitted:
            connection.execute(
                """
                INSERT INTO room_members(room_id, guest_id, joined_at) VALUES (?, ?, ?)
                ON CONFLICT(room_id, guest_id) DO UPDATE SET spectator = 0
                """,
                (room_id, guest_id, now),
            )
            if existing is None:
                claim_lobby_seat(connection, room_id, seat, guest_id)
                record_admitted(connection, room_id, guest_id)
            connection.execute("UPDATE rooms SET updated_at = ? WHERE room_id = ?", (now, room_id))
    if not admitted:
        raise RoomJoinNeedsApproval("Room re-entry requires host approval")
    return store.room(room_id, guest_id)


def join_spectator(
    store: ServerStore, guest_id: str, *, invite_code: str
) -> dict[str, Any]:
    """Watch a public room from an invite link without claiming a seat."""
    from . import store as _store

    now = _store.utc_now()
    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT room_id, status, owner_guest_id, visibility FROM rooms WHERE invite_code_hash = ?",
            (_store.token_hash(invite_code),),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Invite code not found")
        if room["visibility"] != "public" and room["owner_guest_id"] != guest_id:
            raise StoreForbidden("Spectating is available for public games.")
        room_id = str(room["room_id"])
        if room["status"] == "closed" or (
            room["status"] == "open" and not lobby_is_active(connection, room_id, lobby_time())
        ):
            raise StoreConflict("Room is closed")
        if is_room_banned(connection, room_id, guest_id):
            raise StoreForbidden(BANNED_MESSAGE)
        seated = connection.execute(
            "SELECT 1 FROM room_seats WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
        connection.execute(
            """
            INSERT INTO room_members(room_id, guest_id, spectator, joined_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(room_id, guest_id) DO UPDATE SET
                spectator = excluded.spectator
            """,
            (room_id, guest_id, 0 if seated is not None else 1, now),
        )
        connection.execute(
            "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
            (now, room_id),
        )
    return store.room(room_id, guest_id)


def rotate_invite(store: ServerStore, room_id: str, guest_id: str) -> str:
    from . import store as _store

    invite_code = secrets.token_urlsafe(18)
    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if room["owner_guest_id"] != guest_id:
            raise StoreForbidden("Only the room owner can replace the invite code")
        if room["status"] != "open":
            raise StoreConflict("Invite codes cannot change after game start")
        connection.execute(
            "UPDATE rooms SET invite_code_hash = ?, updated_at = ? WHERE room_id = ?",
            (_store.token_hash(invite_code), _store.utc_now(), room_id),
        )
    return invite_code


def remove_seat(
    store: ServerStore, room_id: str, owner_guest_id: str, seat: str, *, expected_token: str | None = None
) -> dict[str, Any]:
    from . import store as _store

    seat = seat.upper()
    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if room["owner_guest_id"] != owner_guest_id:
            raise StoreForbidden("Only the room owner can remove a player")
        if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
            raise StoreConflict("Players cannot be removed after game start")
        target = connection.execute(
            """SELECT s.guest_id, s.deck_id, m.joined_at, a.seat_token, b.seat AS codex_seat FROM room_seats s
               LEFT JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = s.guest_id
               LEFT JOIN room_guest_admission a ON a.room_id = s.room_id AND a.guest_id = s.guest_id
               LEFT JOIN room_codex_seats b ON b.room_id = s.room_id AND b.seat = s.seat
               WHERE s.room_id = ? AND s.seat = ?""",
            (room_id, seat),
        ).fetchone()
        if target is None:
            raise StoreNotFound("Seat not found")
        if target["guest_id"] == owner_guest_id or (seat == "A" and target["codex_seat"] is None):
            raise StoreForbidden("The room owner cannot remove their own seat")
        if target["guest_id"] is None:
            raise StoreConflict(f"Seat {seat} is already open")
        if expected_token is not None and not hmac.compare_digest(
            expected_token,
            removal_token(room_id, target["guest_id"], target["joined_at"], target["seat_token"]),
        ):
            raise StoreConflict("That seat has changed. Review the current players and try again.")
        delegated = next((p for p in personal_seats(connection, room=room_id)
                          if p.replaced and p.seat == seat and p.participant == target["guest_id"]), None)
        if delegated:
            if delegated.owner == owner_guest_id:
                raise StoreConflict("Use Reclaim my seat to take back your position.")
            connection.execute("DELETE FROM room_members WHERE room_id=? AND guest_id=?",
                               (room_id, delegated.owner))
            record_removed(connection, room_id, delegated.owner)
        connection.execute(
            "UPDATE room_seats SET guest_id = NULL, deck_id = NULL, ready = 0 WHERE room_id = ? AND seat = ?",
            (room_id, seat),
        )
        connection.execute(
            "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
            (room_id, target["guest_id"]),
        )
        removed_bot = connection.execute(
            "DELETE FROM room_codex_seats WHERE room_id = ? AND seat = ?",
            (room_id, seat),
        ).rowcount
        if removed_bot:
            connection.execute("DELETE FROM decks WHERE deck_id = ?", (target["deck_id"],))
            connection.execute("DELETE FROM guest_sessions WHERE guest_id = ?", (target["guest_id"],))
            if delegated:
                store._restore_lobby_backfill(connection, room_id, seat, owner_guest_id)
        else:
            record_removed(connection, room_id, target["guest_id"])
            store._restore_lobby_backfill(connection, room_id, seat, owner_guest_id)
        connection.execute(
            "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
            (_store.utc_now(), room_id),
        )
    return store.room(room_id, owner_guest_id)


def leave_room(store: ServerStore, room_id: str, guest_id: str) -> None:
    from . import store as _store

    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        member = connection.execute(
            "SELECT spectator FROM room_members WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
        if member is None:
            raise StoreForbidden("Guest is not a member of this room")
        delegation = delegated_seat(connection, room_id, guest_id) if member["spectator"] else None
        if delegation and room["owner_guest_id"] != guest_id:
            reclaim(connection, delegation, _store.utc_now())
        elif bool(member["spectator"]) and room["owner_guest_id"] != guest_id:
            connection.execute(
                "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            )
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (_store.utc_now(), room_id),
            )
            return
        if room["owner_guest_id"] == guest_id:
            if any(p.replaced and p.owner != guest_id for p in personal_seats(connection, room=room_id)):
                raise StoreForbidden("The owner must replace the room instead")
            if (
                room["status"] == "open"
                and connection.execute(
                    """
                    SELECT 1 FROM room_seats s WHERE s.room_id = ? AND s.guest_id != ? AND NOT EXISTS (
                        SELECT 1 FROM room_codex_seats b WHERE b.room_id = s.room_id AND b.seat = s.seat
                    ) LIMIT 1
                    """,
                    (room_id, guest_id),
                ).fetchone()
                is None
            ):
                close_lobby(connection, room_id, lobby_time())
                return
            raise StoreForbidden("The owner must replace the room instead")
        if room["status"] != "open":
            raise StoreConflict("A player cannot leave after game start")
        target = connection.execute(
            "SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
        if target is None:
            raise StoreForbidden("Guest does not occupy a seat in this room")
        connection.execute(
            "UPDATE room_seats SET guest_id = NULL, deck_id = NULL, ready = 0 WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        )
        connection.execute(
            "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        )
        record_voluntary_departure(connection, room_id, guest_id)
        store._restore_lobby_backfill(connection, room_id, target["seat"], room["owner_guest_id"])
        connection.execute(
            "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
            (_store.utc_now(), room_id),
        )


def expire_lobbies(store: ServerStore) -> None:
    with store._connection(write=True) as connection:
        close_expired_lobbies(connection, lobby_time())


def set_table_map(store: ServerStore, room_id: str, guest_id: str, environment: str | None) -> None:
    with store._connection(write=True) as connection:
        write_table_map(connection, room_id, guest_id, environment)


def room(store: ServerStore, room_id: str, guest_id: str) -> dict[str, Any]:
    now = lobby_time()
    with store._connection() as connection:
        # Membership, participant and assignment must describe one roster, even
        # if another connection removes and refills a seat during this read.
        connection.execute("BEGIN")
        member = connection.execute(
            "SELECT spectator FROM room_members WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
        if member is None:
            raise StoreForbidden("Guest is not a room member")
        row = room_projection_row(connection, room_id)
        if row is None:
            raise StoreNotFound("Room not found")
        require_spectator_access(connection, row, guest_id, bool(member["spectator"]))
        seats = room_seat_rows(connection, room_id)
        pilots = {p.seat: p for p in personal_seats(connection, room=room_id, include_closed=True)}
        open_lobby = row["status"] == "open" and row["game_id"] is None
        expires = row["lobby_expires"]
        expired = open_lobby and (not expires or expires <= now.isoformat())
        is_owner = row["owner_guest_id"] == guest_id
        requests = pending_join_requests(connection, room_id) if is_owner and open_lobby and not expired else None
    spectator = bool(member["spectator"])
    participant = not spectator or is_owner or any(p.owner == guest_id and p.replaced for p in pilots.values())
    if open_lobby and not expired and participant and expires <= (now + LEASE_RENEWAL).isoformat():
        with store._connection(write=True) as connection:
            refresh_lobby_lease(connection, room_id, guest_id, now)
    return project_room(
        room_id,
        row,
        seats,
        guest_id,
        spectator=spectator,
        is_owner=is_owner,
        pilots=pilots,
        expired=expired,
        requests=requests,
    )


def guest_seat(store: ServerStore, room_id: str, guest_id: str) -> str:
    with store._connection() as connection:
        row = connection.execute(
            "SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
    if row is None:
        raise StoreForbidden("Guest does not occupy a seat in this room")
    return str(row["seat"])
