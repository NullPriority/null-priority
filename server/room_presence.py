from __future__ import annotations

"""Lobby admission, recipient-bound invitations, and private playgroups."""

import asyncio
from datetime import datetime, timedelta, timezone
import re
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field, StringConstraints

from .lobby_lifecycle import (
    APPROVAL_REQUIRED, BANNED_MESSAGE, ProxyPolicy, can_request_seat, decide_join_request, is_room_banned,
    lobby_is_active, lobby_time, record_admitted, save_room_rule_zero,
)
from .room_codex_backfill import AVAILABLE_SEAT, claim_lobby_seat, has_backfills, seat_for_join
from .request_auth import (
    RequestRuntime, StrictModel, _csrf, _guest, _runtime, _translate_store_error, same_http_origin,
)
from .store import ServerStore, StoreForbidden, StoreNotFound


_ID = re.compile(r"[a-f0-9]{32}")
_PRESENCE_TTL = timedelta(seconds=60)
_PRESENCE_RENEWAL = timedelta(seconds=30)
_INVITE_TTL = timedelta(minutes=5)
_ROOM_LIMIT = 24
_PLAYER_LIMIT = 40
_INVITE_LIMIT = 20
_PLAYGROUP_PAGE_SIZE = 24
_PLAYGROUP_SOURCE_LIMIT = 12
_Seat = Literal["A", "B", "C", "D"]
_Kind = Literal["seat", "watch"]
_GroupName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
_RoomId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


def initialize_room_presence(connection: sqlite3.Connection) -> None:
    """Install the presence tables and indexes in the caller's transaction."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_player_presence (
            guest_id TEXT PRIMARY KEY NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            presence_id TEXT UNIQUE NOT NULL,
            expires_at TEXT NOT NULL,
            allow_private_profile INTEGER NOT NULL DEFAULT 0 CHECK (allow_private_profile IN (0, 1))
        )
    """)
    columns = {column[1] for column in connection.execute("PRAGMA table_info(room_player_presence)")}
    if "allow_private_profile" not in columns:
        connection.execute("""
            ALTER TABLE room_player_presence ADD COLUMN allow_private_profile INTEGER NOT NULL DEFAULT 0
            CHECK (allow_private_profile IN (0, 1))
        """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_pod_readiness (
            guest_id TEXT PRIMARY KEY NOT NULL REFERENCES room_player_presence(guest_id) ON DELETE CASCADE,
            format_profile TEXT NOT NULL CHECK (format_profile IN ('commander_duel', 'commander_multiplayer')),
            expected_minutes INTEGER NOT NULL
                CHECK (typeof(expected_minutes) = 'integer' AND expected_minutes BETWEEN 1 AND 720)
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
            preferred_seat TEXT CHECK (preferred_seat IS NULL OR (kind = 'seat' AND preferred_seat IN ('A', 'B', 'C', 'D'))),
            UNIQUE (room_id, target_guest_id, kind),
            CHECK (inviter_guest_id != target_guest_id)
        )
    """)
    invite_columns = {column[1] for column in connection.execute("PRAGMA table_info(room_player_invites)")}
    if "preferred_seat" not in invite_columns:
        connection.execute("""
            ALTER TABLE room_player_invites ADD COLUMN preferred_seat TEXT
            CHECK (preferred_seat IS NULL OR (kind = 'seat' AND preferred_seat IN ('A', 'B', 'C', 'D')))
        """)
    connection.execute("CREATE INDEX IF NOT EXISTS room_presence_expiry ON room_player_presence(expires_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS room_invite_expiry ON room_player_invites(expires_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS room_invite_recipient ON room_player_invites(target_guest_id, expires_at)")
    connection.execute("DROP INDEX IF EXISTS room_open_public_directory")
    connection.execute("""
        CREATE INDEX IF NOT EXISTS room_open_directory ON rooms(updated_at DESC, room_id) WHERE status = 'open'
    """)

    _initialize_playgroups(connection)


def _initialize_playgroups(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS saved_playgroups (
            playgroup_id TEXT PRIMARY KEY NOT NULL,
            owner_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS saved_playgroup_members (
            playgroup_id TEXT NOT NULL REFERENCES saved_playgroups(playgroup_id) ON DELETE CASCADE,
            guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            preferred_seat TEXT NOT NULL CHECK (preferred_seat IN ('A', 'B', 'C', 'D')),
            PRIMARY KEY (playgroup_id, guest_id),
            UNIQUE (playgroup_id, preferred_seat)
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS saved_playgroups_owner ON saved_playgroups(owner_guest_id, created_at DESC, playgroup_id DESC)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS room_playgroup_rosters_owner ON rooms(owner_guest_id, created_at DESC, room_id DESC)
    """)

class _Join(StrictModel):
    seat: _Seat | None = None


class _PodReadiness(StrictModel):
    format_profile: Literal["commander_duel", "commander_multiplayer"]
    expected_minutes: int = Field(strict=True, ge=1, le=720)


class _Presence(StrictModel):
    available: bool = Field(strict=True)
    allow_private_profile: bool = Field(default=False, strict=True)
    pod_ready: _PodReadiness | None = None


class _Invite(StrictModel):
    player_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    kind: _Kind


class _JoinDecision(StrictModel):
    decision: Literal["permit_once", "ban"]


class _PlaygroupCreate(StrictModel):
    name: _GroupName
    room_id: _RoomId


class _PlaygroupUpdate(StrictModel):
    name: _GroupName | None = None
    room_id: _RoomId | None = None


class _RuleZero(StrictModel):
    bracket: int | None = Field(default=None, strict=True, ge=1, le=5)
    proxy_policy: ProxyPolicy | None = None
    house_rules: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    expected_minutes: int | None = Field(default=None, strict=True, ge=1, le=720)


async def maintain_lobby_leases(store: ServerStore) -> None:
    while True:
        await asyncio.to_thread(store.expire_lobbies)
        await asyncio.sleep(30)


def _private(value: dict) -> JSONResponse:
    return JSONResponse(value, headers={"Cache-Control": "private, no-store"})


def _same_origin(request: Request) -> None:
    origins = request.headers.getlist("origin")
    base = request.base_url
    if len(origins) != 1 or not same_http_origin(origins[0], f"{base.scheme}://{base.netloc}"):
        raise HTTPException(403, "Room actions must use the current Null Priority site.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _public_rooms(store: ServerStore) -> list[dict]:
    with store._connection() as connection:
        rows = connection.execute(f"""
            SELECT r.room_id, CASE WHEN r.visibility = 'public' THEN host.display_name ELSE '' END AS host_name,
                   r.seat_count, r.status, r.format_profile, r.visibility,
                   (SELECT COUNT(*) FROM room_seats filled WHERE filled.room_id = r.room_id
                    AND filled.guest_id IS NOT NULL) AS occupied,
                   EXISTS (SELECT 1 FROM room_seats s WHERE s.room_id = r.room_id AND {AVAILABLE_SEAT}) AS joinable
            FROM rooms r JOIN guest_sessions host ON host.guest_id = r.owner_guest_id
            JOIN room_lobby_leases l ON l.room_id = r.room_id AND l.expires_at > ?
            WHERE r.status = 'open' AND host.revoked_at IS NULL AND host.is_system_account = 0
              AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = r.room_id)
            ORDER BY r.updated_at DESC, r.room_id LIMIT ?
        """, (lobby_time().isoformat(), _ROOM_LIMIT)).fetchall()
    result = []
    for row in rows:
        summary = dict(row)
        joinable = summary.pop("joinable")
        if joinable and row["occupied"] >= row["seat_count"]:
            summary["joinable"] = True
        result.append(summary)
    return result


def _room_view(store: ServerStore, room_id: str, guest_id: str) -> dict:
    try:
        return store.room(room_id, guest_id)
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc


def _claim_seat(
    connection: sqlite3.Connection, room_id: str, guest_id: str, seat: _Seat | None, now: str,
    *, preferred_seat: _Seat | None = None,
) -> bool:
    if is_room_banned(connection, room_id, guest_id):
        raise HTTPException(403, BANNED_MESSAGE)
    existing = connection.execute("SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
                                  (room_id, guest_id)).fetchone()
    if existing is not None:
        if seat is not None and seat != existing["seat"] and not has_backfills(connection, room_id):
            raise HTTPException(409, "You already occupy another seat in this room.")
    else:
        target = seat_for_join(connection, room_id, seat, preferred_seat)
        if target is None:
            if seat is None or has_backfills(connection, room_id):
                raise HTTPException(409, "This room has no open seats.")
            raise HTTPException(404, "Seat not found.")
        if not target["available"]:
            raise HTTPException(409, "That seat is already occupied.")
        if not can_request_seat(connection, room_id, guest_id):
            return False
        claim_lobby_seat(connection, room_id, target["seat"], guest_id)
        record_admitted(connection, room_id, guest_id)
    _record_membership(connection, room_id, guest_id, False, now)
    return True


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
        now = lobby_time()
        if room["status"] != "open" or not lobby_is_active(connection, room_id, now):
            raise HTTPException(409, "This room is no longer open for seats.")
        admitted = _claim_seat(connection, room_id, guest_id, seat, now.isoformat())
    if not admitted:
        raise HTTPException(409, APPROVAL_REQUIRED)
    return _room_view(store, room_id, guest_id)


def _pending_invites(connection: sqlite3.Connection, guest_id: str, now: str) -> list[dict]:
    rows = connection.execute("""
        SELECT i.invite_id AS id, host.display_name AS host_name, r.format_profile, i.kind, i.expires_at
        FROM room_player_invites i JOIN rooms r ON r.room_id = i.room_id
        JOIN guest_sessions host ON host.guest_id = r.owner_guest_id AND host.revoked_at IS NULL
        JOIN room_members sender ON sender.room_id = i.room_id AND sender.guest_id = i.inviter_guest_id
        JOIN room_seats seat ON seat.room_id = i.room_id AND seat.guest_id = i.inviter_guest_id
        JOIN guest_sessions inviter ON inviter.guest_id = i.inviter_guest_id AND inviter.revoked_at IS NULL
        WHERE i.target_guest_id = ? AND i.expires_at > ? AND host.is_system_account = 0
          AND inviter.is_system_account = 0 AND sender.spectator = 0 AND r.status != 'closed'
          AND (r.status != 'open' OR EXISTS (SELECT 1 FROM room_lobby_leases l WHERE l.room_id = r.room_id AND l.expires_at > ?))
          AND NOT EXISTS (SELECT 1 FROM room_guest_admission a WHERE a.room_id = r.room_id AND a.guest_id = i.target_guest_id AND a.decision = 'ban')
          AND ((i.kind = 'watch' AND r.visibility = 'public') OR (i.kind = 'seat' AND r.status = 'open' AND EXISTS (
              SELECT 1 FROM room_seats claimable WHERE claimable.room_id = r.room_id
                AND (claimable.guest_id IS NULL OR claimable.guest_id = i.target_guest_id)
          )))
        ORDER BY i.expires_at, i.invite_id LIMIT ?
    """, (guest_id, now, now, _INVITE_LIMIT)).fetchall()
    return [dict(row) for row in rows]


def _pod_readiness(row: sqlite3.Row) -> dict[str, str | int] | None:
    if row["pod_format"] is None:
        return None
    return {"format_profile": row["pod_format"], "expected_minutes": row["pod_minutes"]}


def _presence_status(
    connection: sqlite3.Connection, guest_id: str, body: _Presence, current: datetime,
) -> tuple[bool, bool, dict[str, str | int] | None]:
    row = connection.execute("""
        SELECT guest.is_system_account, profile.is_public, presence.expires_at, presence.allow_private_profile,
               pod.format_profile AS pod_format, pod.expected_minutes AS pod_minutes
        FROM guest_sessions guest
        LEFT JOIN profile_social profile ON profile.guest_id = guest.guest_id
        LEFT JOIN room_player_presence presence ON presence.guest_id = guest.guest_id
        LEFT JOIN room_pod_readiness pod ON pod.guest_id = presence.guest_id
        WHERE guest.guest_id = ? AND guest.revoked_at IS NULL
    """, (guest_id,)).fetchone()
    if row is None:
        return False, False, None
    discoverable = body.allow_private_profile or bool(row["is_public"])
    available = body.available and discoverable and not row["is_system_account"]
    expires_at = row["expires_at"]
    if not available:
        return False, expires_at is not None, None
    ready = _pod_readiness(row) if expires_at is not None and expires_at > current.isoformat() else None
    renewal_due = expires_at is None or expires_at <= (current + _PRESENCE_RENEWAL).isoformat()
    requested = body.pod_ready.model_dump() if body.pod_ready is not None else None
    readiness_change = "pod_ready" in body.model_fields_set and requested != ready
    return True, renewal_due or row["allow_private_profile"] != body.allow_private_profile or readiness_change, ready


def _presence_response(
    connection: sqlite3.Connection, guest_id: str, now: str, available: bool,
    ready: dict[str, str | int] | None,
) -> dict:
    return {
        "available": available, "invites": _pending_invites(connection, guest_id, now),
        **({"pod_ready": ready} if ready is not None else {}),
    }


def _write_pod_readiness(
    connection: sqlite3.Connection, guest_id: str, choice: _PodReadiness | None,
) -> dict[str, str | int] | None:
    if choice is None:
        connection.execute("DELETE FROM room_pod_readiness WHERE guest_id = ?", (guest_id,))
        return None
    connection.execute("""
        INSERT INTO room_pod_readiness (guest_id, format_profile, expected_minutes) VALUES (?, ?, ?)
        ON CONFLICT(guest_id) DO UPDATE SET
            format_profile = excluded.format_profile, expected_minutes = excluded.expected_minutes
    """, (guest_id, choice.format_profile, choice.expected_minutes))
    return choice.model_dump()


def _presence(store: ServerStore, guest_id: str, body: _Presence) -> dict:
    with store._connection() as connection:
        current = _now()
        available, change, ready = _presence_status(connection, guest_id, body, current)
        if not change:
            return _presence_response(connection, guest_id, current.isoformat(), available, ready)
    with store._connection(write=True) as connection:
        current = _now()
        now = current.isoformat()
        available, change, ready = _presence_status(connection, guest_id, body, current)
        if change:
            connection.execute("DELETE FROM room_player_presence WHERE expires_at <= ?", (now,))
            connection.execute("DELETE FROM room_player_invites WHERE expires_at <= ?", (now,))
            if available:
                connection.execute("""
                    INSERT INTO room_player_presence (guest_id, presence_id, expires_at, allow_private_profile)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(guest_id) DO UPDATE SET
                        expires_at = excluded.expires_at, allow_private_profile = excluded.allow_private_profile
                """, (guest_id, uuid4().hex, (current + _PRESENCE_TTL).isoformat(), body.allow_private_profile))
                if "pod_ready" in body.model_fields_set:
                    ready = _write_pod_readiness(connection, guest_id, body.pod_ready)
            else:
                connection.execute("DELETE FROM room_player_presence WHERE guest_id = ?", (guest_id,))
        return _presence_response(connection, guest_id, now, available, ready)


def _seated_room(connection: sqlite3.Connection, room_id: str, guest_id: str) -> sqlite3.Row | None:
    return connection.execute("""
        SELECT r.status, r.owner_guest_id, r.visibility FROM rooms r
        JOIN room_seats s ON s.room_id = r.room_id AND s.guest_id = ?
        JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = s.guest_id AND m.spectator = 0
        JOIN guest_sessions g ON g.guest_id = s.guest_id AND g.revoked_at IS NULL
        JOIN guest_sessions host ON host.guest_id = r.owner_guest_id AND host.revoked_at IS NULL
        WHERE r.room_id = ? AND r.status != 'closed' AND (r.status != 'open' OR EXISTS (
            SELECT 1 FROM room_lobby_leases l WHERE l.room_id = r.room_id AND l.expires_at > ?
        ))
    """, (guest_id, room_id, lobby_time().isoformat())).fetchone()


_AVAILABLE_PLAYER = """
    JOIN guest_sessions g ON g.guest_id = p.guest_id
    LEFT JOIN profile_social profile ON profile.guest_id = p.guest_id
    WHERE p.expires_at > :now AND p.guest_id != :guest_id AND g.revoked_at IS NULL AND g.is_system_account = 0
      AND (p.allow_private_profile = 1 OR profile.is_public = 1)
      AND NOT EXISTS (SELECT 1 FROM room_seats s WHERE s.room_id = :room_id AND s.guest_id = p.guest_id)
      AND NOT EXISTS (SELECT 1 FROM room_guest_admission a
                      WHERE a.room_id = :room_id AND a.guest_id = p.guest_id AND a.decision = 'ban')
"""


def _online_players(store: ServerStore, room_id: str, guest_id: str, kind: _Kind | None = None) -> list[dict]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        room = _seated_room(connection, room_id, guest_id)
        if room is None:
            raise HTTPException(403, "Only seated players can see available invite recipients.")
        show_readiness = kind == "seat" and room["status"] == "open" and connection.execute(
            "SELECT 1 FROM room_seats WHERE room_id = ? AND guest_id IS NULL LIMIT 1", (room_id,),
        ).fetchone() is not None
        rows = connection.execute(
            """SELECT p.presence_id AS id, g.display_name, pod.format_profile AS pod_format,
                      pod.expected_minutes AS pod_minutes, EXISTS (
                          SELECT 1 FROM profile_friendships f
                          WHERE f.first_guest_id = MIN(:guest_id, p.guest_id)
                            AND f.second_guest_id = MAX(:guest_id, p.guest_id) AND f.accepted_at IS NOT NULL
                      ) AS friend
               FROM room_player_presence p
               LEFT JOIN room_pod_readiness pod ON pod.guest_id = p.guest_id AND :show_readiness"""
            + _AVAILABLE_PLAYER + " ORDER BY friend DESC, p.expires_at DESC, p.guest_id LIMIT :limit",
            {"now": _now().isoformat(), "guest_id": guest_id, "room_id": room_id, "limit": _PLAYER_LIMIT,
             "show_readiness": show_readiness},
        ).fetchall()
    return [
        {"id": row["id"], "display_name": row["display_name"],
         **({"friend": True} if row["friend"] else {}),
         **({"pod_ready": ready} if (ready := _pod_readiness(row)) else {})}
        for row in rows
    ]


def _require_open_seat(connection: sqlite3.Connection, room_id: str, status: str) -> None:
    if status != "open" or seat_for_join(connection, room_id) is None:
        raise HTTPException(409, "This room has no open seats.")


def _require_public_watch(visibility: str) -> None:
    if visibility != "public":
        raise HTTPException(403, "Only public tables can be watched.")


def _write_player_invite(
    connection: sqlite3.Connection, room_id: str, guest_id: str, target_id: str, kind: _Kind, current: datetime,
    *, preferred_seat: _Seat | None = None,
) -> bool:
    written = connection.execute("""
        INSERT INTO room_player_invites
            (invite_id, room_id, inviter_guest_id, target_guest_id, kind, expires_at, preferred_seat)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(room_id, target_guest_id, kind) DO UPDATE SET
            invite_id = excluded.invite_id, inviter_guest_id = excluded.inviter_guest_id,
            expires_at = excluded.expires_at, preferred_seat = excluded.preferred_seat
        WHERE room_player_invites.expires_at <= ? OR NOT EXISTS (
            SELECT 1 FROM room_seats seat
            JOIN room_members member ON member.room_id = seat.room_id AND member.guest_id = seat.guest_id
            JOIN guest_sessions sender ON sender.guest_id = seat.guest_id
            WHERE seat.room_id = room_player_invites.room_id AND seat.guest_id = room_player_invites.inviter_guest_id
              AND member.spectator = 0 AND sender.revoked_at IS NULL
        )
    """, (uuid4().hex, room_id, guest_id, target_id, kind, (current + _INVITE_TTL).isoformat(), preferred_seat,
          current.isoformat()))
    return written.rowcount == 1


def _invite_player(store: ServerStore, room_id: str, guest_id: str, player_id: str, kind: _Kind) -> None:
    with store._connection(write=True) as connection:
        room = _seated_room(connection, room_id, guest_id)
        if room is None:
            raise HTTPException(403, "Only seated players can invite online players.")
        if kind == "seat":
            _require_open_seat(connection, room_id, room["status"])
        else:
            _require_public_watch(room["visibility"])
        current = _now()
        target = connection.execute(
            "SELECT p.guest_id FROM room_player_presence p " + _AVAILABLE_PLAYER + " AND p.presence_id = :player_id",
            {"now": current.isoformat(), "guest_id": guest_id, "room_id": room_id, "player_id": player_id},
        ).fetchone()
        if target is None:
            raise HTTPException(404, "An available player was not found.")
        _write_player_invite(connection, room_id, guest_id, target["guest_id"], kind, current)


def _manage_invite(store: ServerStore, guest_id: str, invite_id: str, *, accept: bool) -> dict:
    missing = HTTPException(404, "Room invitation not found.")
    if not _ID.fullmatch(invite_id):
        raise missing
    with store._connection(write=True) as connection:
        now = _now().isoformat()
        invite = connection.execute("""
            SELECT room_id, inviter_guest_id, kind, preferred_seat FROM room_player_invites
            WHERE invite_id = ? AND target_guest_id = ? AND expires_at > ?
        """, (invite_id, guest_id, now)).fetchone()
        if invite is None:
            raise missing
        if not accept:
            connection.execute("DELETE FROM room_player_invites WHERE invite_id = ?", (invite_id,))
            return {"dismissed": True}
        room_id = invite["room_id"]
        room = _seated_room(connection, room_id, invite["inviter_guest_id"])
        if room is None:
            raise missing
        if is_room_banned(connection, room_id, guest_id):
            raise HTTPException(403, BANNED_MESSAGE)
        admitted = True
        if invite["kind"] == "seat":
            if room["status"] != "open":
                raise HTTPException(409, "This room is no longer open for seats.")
            admitted = _claim_seat(connection, room_id, guest_id, None, now, preferred_seat=invite["preferred_seat"])
        else:
            _require_public_watch(room["visibility"])
            seated = connection.execute("SELECT 1 FROM room_seats WHERE room_id = ? AND guest_id = ?",
                                        (room_id, guest_id)).fetchone()
            _record_membership(connection, room_id, guest_id, seated is None, now)
        if admitted:
            connection.execute("DELETE FROM room_player_invites WHERE invite_id = ?", (invite_id,))
    if not admitted:
        raise HTTPException(409, APPROVAL_REQUIRED)
    return {"room": _room_view(store, room_id, guest_id)}


def _review_join_request(store: ServerStore, room_id: str, guest_id: str, request_id: str, decision: str) -> dict:
    with store._connection(write=True) as connection:
        room = connection.execute("SELECT owner_guest_id, status FROM rooms WHERE room_id = ?", (room_id,)).fetchone()
        if room is None or room["owner_guest_id"] != guest_id:
            raise HTTPException(404, "Room join request not found.")
        if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
            raise HTTPException(409, "This room is no longer accepting join requests.")
        if not _ID.fullmatch(request_id) or not decide_join_request(connection, room_id, request_id, decision):
            raise HTTPException(404, "Room join request not found.")
        if decision == "ban":
            target = connection.execute("SELECT guest_id FROM room_guest_admission WHERE request_id = ?", (request_id,)).fetchone()
            connection.execute("DELETE FROM room_members WHERE room_id = ? AND guest_id = ? AND spectator = 1",
                               (room_id, target["guest_id"]))
    return _room_view(store, room_id, guest_id)


_PLAYGROUP_ROSTER = """
    FROM room_seats s
    JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = s.guest_id AND m.spectator = 0
    JOIN guest_sessions g ON g.guest_id = s.guest_id AND g.revoked_at IS NULL
    WHERE s.room_id = {room} AND s.guest_id != :owner AND g.is_system_account = 0
      AND NOT EXISTS (SELECT 1 FROM room_codex_seats codex WHERE codex.room_id = s.room_id AND codex.seat = s.seat)
"""


def _hosted_playgroup_sources(connection: sqlite3.Connection, guest_id: str) -> list[dict]:
    roster = _PLAYGROUP_ROSTER.format(room="r.room_id")
    rows = connection.execute(f"""
        WITH hosted AS (
            SELECT r.room_id, r.format_profile, r.created_at,
                (SELECT group_concat(display_name, ', ') FROM (
                    SELECT g.display_name {roster} ORDER BY s.seat
                )) AS roster
            FROM rooms r WHERE r.owner_guest_id = :owner
        )
        SELECT room_id, format_profile, created_at, roster FROM hosted WHERE roster IS NOT NULL
        ORDER BY created_at DESC, room_id DESC LIMIT :limit
    """, {"owner": guest_id, "limit": _PLAYGROUP_SOURCE_LIMIT})
    return [dict(row) for row in rows]


def _playgroup_roster(connection: sqlite3.Connection, guest_id: str, room_id: str) -> list[sqlite3.Row]:
    if connection.execute(
        "SELECT 1 FROM rooms WHERE room_id = ? AND owner_guest_id = ?", (room_id, guest_id),
    ).fetchone() is None:
        raise HTTPException(404, "Hosted table not found.")
    rows = connection.execute(
        "SELECT s.guest_id, s.seat " + _PLAYGROUP_ROSTER.format(room=":room_id") + " ORDER BY s.seat",
        {"owner": guest_id, "room_id": room_id},
    ).fetchall()
    if not rows:
        raise HTTPException(409, "Seat another human player before saving this roster.")
    return rows


def _require_playgroup(connection: sqlite3.Connection, guest_id: str, playgroup_id: str) -> sqlite3.Row:
    row = connection.execute("""
        SELECT playgroup_id, name, created_at FROM saved_playgroups WHERE playgroup_id = ? AND owner_guest_id = ?
    """, (playgroup_id, guest_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Saved playgroup not found.")
    return row


def _playgroup_views(connection: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict]:
    groups = {row["playgroup_id"]: {"id": row["playgroup_id"], "name": row["name"], "members": []} for row in rows}
    if not groups:
        return []
    placeholders = ", ".join("?" for _ in groups)
    members = connection.execute(f"""
        SELECT member.playgroup_id, g.display_name, member.preferred_seat
        FROM saved_playgroup_members member JOIN guest_sessions g ON g.guest_id = member.guest_id
        WHERE member.playgroup_id IN ({placeholders}) AND g.revoked_at IS NULL AND g.is_system_account = 0
        ORDER BY member.preferred_seat
    """, tuple(groups))
    for member in members:
        groups[member["playgroup_id"]]["members"].append({
            "display_name": member["display_name"], "preferred_seat": member["preferred_seat"],
        })
    return list(groups.values())


def _list_playgroups(store: ServerStore, guest_id: str, before: str | None) -> dict:
    with store._connection() as connection:
        connection.execute("BEGIN")
        params = {"owner": guest_id, "limit": _PLAYGROUP_PAGE_SIZE + 1}
        before_clause = ""
        if before is not None:
            date, _, group_id = before.partition("/")
            if not date or not _ID.fullmatch(group_id):
                raise HTTPException(422, "Invalid playgroup page.")
            params.update(date=date, group_id=group_id)
            before_clause = " AND (created_at, playgroup_id) < (:date, :group_id)"
        rows = connection.execute("""
            SELECT playgroup_id, name, created_at FROM saved_playgroups WHERE owner_guest_id = :owner
        """ + before_clause + " ORDER BY created_at DESC, playgroup_id DESC LIMIT :limit", params).fetchall()
        page = rows[:_PLAYGROUP_PAGE_SIZE]
        next_page = None
        if len(rows) > _PLAYGROUP_PAGE_SIZE:
            final = page[-1]
            next_page = f"{final['created_at']}/{final['playgroup_id']}"
        return {
            "playgroups": _playgroup_views(connection, page),
            "next_page": next_page,
            "hosted_tables": _hosted_playgroup_sources(connection, guest_id) if before is None else [],
        }


def _save_playgroup(
    store: ServerStore, guest_id: str, body: _PlaygroupCreate | _PlaygroupUpdate, playgroup_id: str | None = None,
) -> dict:
    if body.name is None and body.room_id is None:
        raise HTTPException(422, "Provide a name or an owned table roster.")
    with store._connection(write=True) as connection:
        if playgroup_id is None:
            playgroup_id = uuid4().hex
            connection.execute("""
                INSERT INTO saved_playgroups (playgroup_id, owner_guest_id, name, created_at) VALUES (?, ?, ?, ?)
            """, (playgroup_id, guest_id, body.name, _now().isoformat()))
        else:
            _require_playgroup(connection, guest_id, playgroup_id)
            if body.name is not None:
                connection.execute(
                    "UPDATE saved_playgroups SET name = ? WHERE playgroup_id = ?", (body.name, playgroup_id),
                )
        if body.room_id is not None:
            roster = _playgroup_roster(connection, guest_id, body.room_id)
            connection.execute("DELETE FROM saved_playgroup_members WHERE playgroup_id = ?", (playgroup_id,))
            connection.executemany("""
                INSERT INTO saved_playgroup_members (playgroup_id, guest_id, preferred_seat) VALUES (?, ?, ?)
            """, [(playgroup_id, seat["guest_id"], seat["seat"]) for seat in roster])
        return {"playgroup": _playgroup_views(connection, [_require_playgroup(connection, guest_id, playgroup_id)])[0]}


def _remove_playgroup(store: ServerStore, guest_id: str, playgroup_id: str) -> dict:
    with store._connection(write=True) as connection:
        removed = connection.execute(
            "DELETE FROM saved_playgroups WHERE playgroup_id = ? AND owner_guest_id = ?", (playgroup_id, guest_id),
        )
        if removed.rowcount == 0:
            raise HTTPException(404, "Saved playgroup not found.")
    return {"removed": True}


def _invite_playgroup(store: ServerStore, guest_id: str, room_id: str, playgroup_id: str) -> dict:
    with store._connection(write=True) as connection:
        _require_playgroup(connection, guest_id, playgroup_id)
        room = _seated_room(connection, room_id, guest_id)
        if room is None or room["owner_guest_id"] != guest_id:
            raise HTTPException(403, "Only a seated room host can invite a saved playgroup.")
        _require_open_seat(connection, room_id, room["status"])
        current = _now()
        recipients = connection.execute("""
            SELECT p.guest_id, member.preferred_seat
            FROM saved_playgroup_members member JOIN room_player_presence p ON p.guest_id = member.guest_id
        """ + _AVAILABLE_PLAYER + " AND member.playgroup_id = :playgroup_id ORDER BY member.preferred_seat", {
            "now": current.isoformat(), "guest_id": guest_id, "room_id": room_id, "playgroup_id": playgroup_id,
        }).fetchall()
        sent = sum(
            _write_player_invite(
                connection, room_id, guest_id, recipient["guest_id"], "seat", current,
                preferred_seat=recipient["preferred_seat"],
            )
            for recipient in recipients
        )
    return {"sent": sent, "pending": len(recipients) - sent}


def _update_room_rule_zero(store: ServerStore, room_id: str, guest_id: str, body: _RuleZero) -> dict:
    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT owner_guest_id, status, game_id FROM rooms WHERE room_id = ?", (room_id,),
        ).fetchone()
        if room is None:
            raise HTTPException(404, "Room not found.")
        if room["owner_guest_id"] != guest_id:
            raise HTTPException(403, "Only the room owner can edit the room rules.")
        if room["status"] != "open" or room["game_id"] is not None or not lobby_is_active(connection, room_id, lobby_time()):
            raise HTTPException(409, "Room rules can be edited while the lobby is open.")
        save_room_rule_zero(connection, room_id, {
            "bracket": body.bracket,
            "proxy_policy": body.proxy_policy,
            "house_rules": body.house_rules or "",
            "expected_minutes": body.expected_minutes,
        })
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
        from .admin_dashboard import note_presence
        await asyncio.to_thread(note_presence, runtime.store, guest["guest_id"])
        return _private(await asyncio.to_thread(_presence, runtime.store, guest["guest_id"], body))

    @router.get("/rooms/{room_id}/online-players")
    async def online_players(
        room_id: str, kind: _Kind | None = None, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        players = await asyncio.to_thread(_online_players, runtime.store, room_id, guest["guest_id"], kind)
        return _private({"players": players})

    @router.put("/rooms/{room_id}/join-requests/{request_id}", dependencies=write)
    async def review_join_request(room_id: str, request_id: str, body: _JoinDecision, guest: dict = Depends(_guest),
                                  runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        room = await asyncio.to_thread(_review_join_request, runtime.store, room_id, guest["guest_id"], request_id, body.decision)
        return _private({"room": room})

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

    @router.put("/rooms/{room_id}/rule-zero", dependencies=write)
    async def update_rule_zero(
        room_id: _RoomId, body: _RuleZero, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        return _private(await asyncio.to_thread(_update_room_rule_zero, runtime.store, room_id, guest["guest_id"], body))

    app.include_router(router)
