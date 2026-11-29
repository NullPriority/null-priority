from __future__ import annotations

"""Public lobby admission and private, recipient-bound online invitations."""

import asyncio
from datetime import datetime, timedelta, timezone
import re
import sqlite3
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from .request_auth import RequestRuntime, StrictModel, _csrf, _guest, _runtime, _translate_store_error
from .store import ServerStore, StoreForbidden, StoreNotFound


_ID = re.compile(r"[a-f0-9]{32}")
_PRESENCE_TTL = timedelta(seconds=60)
_INVITE_TTL = timedelta(minutes=5)
_ROOM_LIMIT = 24
_PLAYER_LIMIT = 40
_INVITE_LIMIT = 20
_Seat = Literal["A", "B", "C", "D"]
_Kind = Literal["seat", "watch"]


def initialize_room_presence(connection: sqlite3.Connection) -> None:
    """Install the presence tables and indexes in the caller's transaction."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_player_presence (
            guest_id TEXT PRIMARY KEY NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            presence_id TEXT UNIQUE NOT NULL,
            expires_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_player_invites (
            invite_id TEXT PRIMARY KEY NOT NULL,
            room_id TEXT NOT NULL REFERENCES rooms(room_id) ON DELETE CASCADE,
            inviter_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            target_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('seat', 'watch')),
            expires_at TEXT NOT NULL,
            UNIQUE (room_id, target_guest_id, kind),
            CHECK (inviter_guest_id != target_guest_id)
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS room_presence_expiry ON room_player_presence(expires_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS room_invite_expiry ON room_player_invites(expires_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS room_invite_recipient ON room_player_invites(target_guest_id, expires_at)")
    connection.execute("""
        CREATE INDEX IF NOT EXISTS room_open_public_directory ON rooms(updated_at DESC, room_id)
        WHERE visibility = 'public' AND status = 'open'
    """)


class _Join(StrictModel):
    seat: _Seat | None = None


class _Presence(StrictModel):
    available: bool = Field(strict=True)


class _Invite(StrictModel):
    player_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    kind: _Kind


def _private(value: dict) -> JSONResponse:
    return JSONResponse(value, headers={"Cache-Control": "private, no-store"})


def _origin_tuple(value: str) -> tuple[str, str, int] | None:
    try:
        url = urlsplit(value)
        if url.scheme not in ("http", "https") or url.hostname is None or url.username or url.password:
            return None
        return url.scheme, url.hostname, url.port or (443 if url.scheme == "https" else 80)
    except ValueError:
        return None


def _same_origin(request: Request) -> None:
    origins = request.headers.getlist("origin")
    if len(origins) == 1:
        value = origins[0]
        origin = _origin_tuple(value)
        if origin is not None and origin == _origin_tuple(str(request.base_url)):
            url = urlsplit(value)
            if not (url.path or url.query or url.fragment):
                return
    raise HTTPException(403, "Room actions must use the current Null Priority site.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _public_rooms(store: ServerStore) -> list[dict]:
    with store._connection() as connection:
        rows = connection.execute("""
            SELECT r.room_id, host.display_name AS host_name, r.seat_count, r.status, r.format_profile,
                   (SELECT COUNT(*) FROM room_seats filled WHERE filled.room_id = r.room_id
                    AND filled.guest_id IS NOT NULL) AS occupied
            FROM rooms r JOIN guest_sessions host ON host.guest_id = r.owner_guest_id
            WHERE r.visibility = 'public' AND r.status = 'open' AND host.revoked_at IS NULL
              AND EXISTS (SELECT 1 FROM room_seats s WHERE s.room_id = r.room_id AND s.guest_id IS NULL)
            ORDER BY r.updated_at DESC, r.room_id LIMIT ?
        """, (_ROOM_LIMIT,)).fetchall()
    return [dict(row) for row in rows]


def _room_view(store: ServerStore, room_id: str, guest_id: str) -> dict:
    try:
        return store.room(room_id, guest_id)
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc


def _claim_seat(connection: sqlite3.Connection, room_id: str, guest_id: str, seat: _Seat | None, now: str) -> None:
    existing = connection.execute("SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
                                  (room_id, guest_id)).fetchone()
    if existing is not None:
        if seat is not None and seat != existing["seat"]:
            raise HTTPException(409, "You already occupy another seat in this room.")
    else:
        if seat is None:
            free = connection.execute("SELECT seat FROM room_seats WHERE room_id = ? AND guest_id IS NULL ORDER BY seat LIMIT 1",
                                      (room_id,)).fetchone()
            if free is None:
                raise HTTPException(409, "This room has no open seats.")
            seat = free["seat"]
        target = connection.execute("SELECT guest_id FROM room_seats WHERE room_id = ? AND seat = ?",
                                    (room_id, seat)).fetchone()
        if target is None:
            raise HTTPException(404, "Seat not found.")
        if target["guest_id"] is not None:
            raise HTTPException(409, "That seat is already occupied.")
        connection.execute("UPDATE room_seats SET guest_id = ? WHERE room_id = ? AND seat = ?", (guest_id, room_id, seat))
    _record_membership(connection, room_id, guest_id, False, now)


def _record_membership(connection: sqlite3.Connection, room_id: str, guest_id: str, spectator: bool, now: str) -> None:
    connection.execute("""
        INSERT INTO room_members (room_id, guest_id, spectator, joined_at) VALUES (?, ?, ?, ?)
        ON CONFLICT(room_id, guest_id) DO UPDATE SET spectator = excluded.spectator
    """, (room_id, guest_id, spectator, now))
    connection.execute("UPDATE rooms SET updated_at = ? WHERE room_id = ?", (now, room_id))


def _join_public(store: ServerStore, room_id: str, guest_id: str, seat: _Seat | None) -> dict:
    with store._connection(write=True) as connection:
        room = connection.execute("""
            SELECT r.status FROM rooms r JOIN guest_sessions host ON host.guest_id = r.owner_guest_id
            WHERE r.room_id = ? AND r.visibility = 'public' AND host.revoked_at IS NULL
        """, (room_id,)).fetchone()
        if room is None:
            raise HTTPException(404, "Public room not found.")
        if room["status"] != "open":
            raise HTTPException(409, "This room is no longer open for seats.")
        _claim_seat(connection, room_id, guest_id, seat, _now().isoformat())
    return _room_view(store, room_id, guest_id)


def _presence(store: ServerStore, guest_id: str, available: bool) -> list[dict]:
    with store._connection(write=True) as connection:
        current = _now()
        now = current.isoformat()
        connection.execute("DELETE FROM room_player_presence WHERE expires_at <= ?", (now,))
        connection.execute("DELETE FROM room_player_invites WHERE expires_at <= ?", (now,))
        if available:
            connection.execute("""
                INSERT INTO room_player_presence (guest_id, presence_id, expires_at) VALUES (?, ?, ?)
                ON CONFLICT(guest_id) DO UPDATE SET expires_at = excluded.expires_at
            """, (guest_id, uuid4().hex, (current + _PRESENCE_TTL).isoformat()))
        else:
            connection.execute("DELETE FROM room_player_presence WHERE guest_id = ?", (guest_id,))
        rows = connection.execute("""
            SELECT i.invite_id AS id, host.display_name AS host_name, r.format_profile, i.kind, i.expires_at
            FROM room_player_invites i JOIN rooms r ON r.room_id = i.room_id
            JOIN guest_sessions host ON host.guest_id = r.owner_guest_id AND host.revoked_at IS NULL
            JOIN room_members sender ON sender.room_id = i.room_id AND sender.guest_id = i.inviter_guest_id
            JOIN room_seats seat ON seat.room_id = i.room_id AND seat.guest_id = i.inviter_guest_id
            JOIN guest_sessions inviter ON inviter.guest_id = i.inviter_guest_id AND inviter.revoked_at IS NULL
            WHERE i.target_guest_id = ? AND i.expires_at > ? AND sender.spectator = 0 AND r.status != 'closed'
              AND (i.kind = 'watch' OR (r.status = 'open' AND EXISTS (
                  SELECT 1 FROM room_seats claimable WHERE claimable.room_id = r.room_id
                    AND (claimable.guest_id IS NULL OR claimable.guest_id = i.target_guest_id)
              )))
            ORDER BY i.expires_at DESC, i.invite_id LIMIT ?
        """, (guest_id, now, _INVITE_LIMIT)).fetchall()
    return [dict(row) for row in rows]


def _seated_room(connection: sqlite3.Connection, room_id: str, guest_id: str) -> sqlite3.Row | None:
    return connection.execute("""
        SELECT r.status FROM rooms r
        JOIN room_seats s ON s.room_id = r.room_id AND s.guest_id = ?
        JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = s.guest_id AND m.spectator = 0
        JOIN guest_sessions g ON g.guest_id = s.guest_id AND g.revoked_at IS NULL
        JOIN guest_sessions host ON host.guest_id = r.owner_guest_id AND host.revoked_at IS NULL
        WHERE r.room_id = ? AND r.status != 'closed'
    """, (guest_id, room_id)).fetchone()


def _online_players(store: ServerStore, room_id: str, guest_id: str) -> list[dict]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        if _seated_room(connection, room_id, guest_id) is None:
            raise HTTPException(403, "Only seated players can see available invite recipients.")
        rows = connection.execute("""
            SELECT p.presence_id AS id, g.display_name FROM room_player_presence p
            JOIN guest_sessions g ON g.guest_id = p.guest_id
            WHERE p.expires_at > ? AND p.guest_id != ? AND g.revoked_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM room_seats s WHERE s.room_id = ? AND s.guest_id = p.guest_id)
            ORDER BY p.expires_at DESC, p.guest_id LIMIT ?
        """, (_now().isoformat(), guest_id, room_id, _PLAYER_LIMIT)).fetchall()
    return [dict(row) for row in rows]


def _invite_player(store: ServerStore, room_id: str, guest_id: str, player_id: str, kind: _Kind) -> None:
    with store._connection(write=True) as connection:
        room = _seated_room(connection, room_id, guest_id)
        if room is None:
            raise HTTPException(403, "Only seated players can invite online players.")
        if kind == "seat" and (room["status"] != "open" or connection.execute(
                "SELECT 1 FROM room_seats WHERE room_id = ? AND guest_id IS NULL LIMIT 1", (room_id,),
        ).fetchone() is None):
            raise HTTPException(409, "This room has no open seats.")
        current = _now()
        now = current.isoformat()
        target = connection.execute("""
            SELECT p.guest_id FROM room_player_presence p JOIN guest_sessions g ON g.guest_id = p.guest_id
            WHERE p.presence_id = ? AND p.expires_at > ? AND p.guest_id != ? AND g.revoked_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM room_seats s WHERE s.room_id = ? AND s.guest_id = p.guest_id)
        """, (player_id, now, guest_id, room_id)).fetchone()
        if target is None:
            raise HTTPException(404, "An available player was not found.")
        connection.execute("""
            INSERT INTO room_player_invites (invite_id, room_id, inviter_guest_id, target_guest_id, kind, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(room_id, target_guest_id, kind) DO UPDATE SET
                invite_id = excluded.invite_id, inviter_guest_id = excluded.inviter_guest_id, expires_at = excluded.expires_at
            WHERE room_player_invites.expires_at <= ?
        """, (uuid4().hex, room_id, guest_id, target["guest_id"], kind, (current + _INVITE_TTL).isoformat(), now))


def _manage_invite(store: ServerStore, guest_id: str, invite_id: str, *, accept: bool) -> dict:
    missing = HTTPException(404, "Room invitation not found.")
    if not _ID.fullmatch(invite_id):
        raise missing
    with store._connection(write=True) as connection:
        now = _now().isoformat()
        invite = connection.execute("""
            DELETE FROM room_player_invites WHERE invite_id = ? AND target_guest_id = ? AND expires_at > ?
            RETURNING room_id, inviter_guest_id, kind
        """, (invite_id, guest_id, now)).fetchone()
        if invite is None:
            raise missing
        if not accept:
            return {"dismissed": True}
        room_id = invite["room_id"]
        room = _seated_room(connection, room_id, invite["inviter_guest_id"])
        if room is None:
            raise missing
        if invite["kind"] == "seat":
            if room["status"] != "open":
                raise HTTPException(409, "This room is no longer open for seats.")
            _claim_seat(connection, room_id, guest_id, None, now)
        else:
            seated = connection.execute("SELECT 1 FROM room_seats WHERE room_id = ? AND guest_id = ?",
                                        (room_id, guest_id)).fetchone()
            _record_membership(connection, room_id, guest_id, seated is None, now)
    return {"room": _room_view(store, room_id, guest_id)}


def register_room_presence_routes(app: FastAPI) -> None:
    router = APIRouter(prefix="/api/v1")
    write = [Depends(_same_origin), Depends(_csrf)]

    @router.get("/public/rooms")
    async def public_rooms(_viewer: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        return _private({"rooms": await asyncio.to_thread(_public_rooms, runtime.store)})

    @router.post("/public/rooms/{room_id}/join", dependencies=write)
    async def join_public(
        room_id: str, body: _Join | None = None, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        room = await asyncio.to_thread(_join_public, runtime.store, room_id, guest["guest_id"], body.seat if body else None)
        return _private({"room": room})

    @router.post("/me/presence", dependencies=write)
    async def presence(body: _Presence, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        invites = await asyncio.to_thread(_presence, runtime.store, guest["guest_id"], body.available)
        return _private({"invites": invites})

    @router.get("/rooms/{room_id}/online-players")
    async def online_players(room_id: str, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        players = await asyncio.to_thread(_online_players, runtime.store, room_id, guest["guest_id"])
        return _private({"players": players})

    @router.post("/rooms/{room_id}/player-invites", dependencies=write)
    async def invite_player(
        room_id: str, body: _Invite, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        await asyncio.to_thread(_invite_player, runtime.store, room_id, guest["guest_id"], body.player_id, body.kind)
        return _private({"invited": True})

    @router.post("/me/invites/{invite_id}/accept", dependencies=write)
    async def accept_invite(invite_id: str, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        return _private(await asyncio.to_thread(_manage_invite, runtime.store, guest["guest_id"], invite_id, accept=True))

    @router.delete("/me/invites/{invite_id}", dependencies=write)
    async def dismiss_invite(invite_id: str, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        return _private(await asyncio.to_thread(_manage_invite, runtime.store, guest["guest_id"], invite_id, accept=False))

    app.include_router(router)
