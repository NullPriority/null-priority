from __future__ import annotations

"""Lobby admission, recipient-bound invitations, and private playgroups."""

import asyncio
from datetime import datetime, timedelta, timezone
import re
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field, StringConstraints

from . import discord_invite_sender, discord_invites, discord_presence, discord_social, profile_social
from .lobby_lifecycle import (
    APPROVAL_REQUIRED, BANNED_MESSAGE, ProxyPolicy, can_request_seat, decide_join_request, is_room_banned,
    lobby_is_active, lobby_time, note_lobby_action, record_admitted, save_room_rule_zero,
)
from .room_codex_backfill import AVAILABLE_SEAT, claim_lobby_seat, has_backfills, seat_for_join
from .personal_seats import delegated_seat
from .request_auth import (
    HEX_ID_32_PATTERN, HexId32, RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error, private_json as _private, same_http_origin,
)
from .store import ServerStore, StoreForbidden, StoreNotFound, require_session


_ID = re.compile(r"[a-f0-9]{32}")
_PRESENCE_TTL = timedelta(seconds=60)
_PRESENCE_RENEWAL = timedelta(seconds=30)
_INVITE_TTL = timedelta(minutes=5)
_ROOM_LIMIT = 24
_PLAYER_LIMIT = 40
_INVITE_LIMIT = 20
_Seat = Literal["A", "B", "C", "D"]
_Kind = Literal["seat", "watch"]
_RoomId = Annotated[str, Field(pattern=HEX_ID_32_PATTERN)]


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
    discord_invites.initialize(connection)
    discord_social.initialize(connection)
    invite_columns = {column[1] for column in connection.execute("PRAGMA table_info(room_player_invites)")}
    if "offline_friendship_id" not in invite_columns:
        connection.execute("""
            ALTER TABLE room_player_invites ADD COLUMN offline_friendship_id TEXT
            REFERENCES profile_friendships(friendship_id) ON DELETE CASCADE
        """)
    connection.execute("""
        CREATE TRIGGER IF NOT EXISTS delete_disconnected_invites
        AFTER DELETE ON guest_discord_identities
        BEGIN
            DELETE FROM room_player_invites WHERE offline_friendship_id IS NOT NULL
              AND OLD.guest_id IN (inviter_guest_id, target_guest_id);
        END
    """)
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
    target_invite_id: HexId32 | None = None
    target_friend_id: HexId32 | None = None
    include_friends: bool = Field(default=False, strict=True)
    available: bool = Field(strict=True)
    allow_private_profile: bool = Field(default=False, strict=True)
    pod_ready: _PodReadiness | None = None


class _Invite(StrictModel):
    player_id: HexId32
    kind: _Kind


class _JoinDecision(StrictModel):
    decision: Literal["permit_once", "ban"]


class _RuleZero(StrictModel):
    bracket: int | None = Field(default=None, strict=True, ge=1, le=5)
    proxy_policy: ProxyPolicy | None = None
    house_rules: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    expected_minutes: int | None = Field(default=None, strict=True, ge=1, le=720)


def _presence_targets(store: ServerStore) -> set[str]:
    """Only watch linked friends who allow the additional availability route."""
    with store._connection() as connection:
        return {row[0] for row in connection.execute(
            "SELECT DISTINCT recipient_id FROM discord_offline_friends"
        ) if discord_invite_sender.valid_snowflake(row[0])}


async def send_discord_invites(store: ServerStore) -> None:
    async with asyncio.TaskGroup() as jobs:
        if discord_presence.configured():
            jobs.create_task(store.discord_presence.run(lambda: _presence_targets(store)))
        jobs.create_task(discord_invites.run(store, _pending_invites))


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
    if delegated_seat(connection, room_id, guest_id):
        raise HTTPException(409, "Reclaim your personal seat before joining another seat.")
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
        note_lobby_action(connection, room_id, lobby_time())
    _record_membership(connection, room_id, guest_id, False, now)
    return True


def _record_membership(connection: sqlite3.Connection, room_id: str, guest_id: str, spectator: bool, now: str) -> None:
    connection.execute("""
        INSERT INTO room_members (room_id, guest_id, spectator, joined_at) VALUES (?, ?, ?, ?)
        ON CONFLICT(room_id, guest_id) DO UPDATE SET spectator = excluded.spectator
    """, (room_id, guest_id, spectator, now))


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


def _pending_invites(
    connection: sqlite3.Connection, guest_id: str, now: str, invite_id: str | None = None,
    *, prioritize: str | None = None,
) -> list[dict]:
    """Filter a delivery by exact ID or prioritize a link before paging the same private inbox."""
    rows = connection.execute("""
        SELECT i.invite_id AS id, host.display_name AS host_name, r.format_profile, i.kind, i.expires_at
        FROM room_player_invites i JOIN rooms r ON r.room_id = i.room_id
        JOIN guest_sessions host ON host.guest_id = r.owner_guest_id AND host.revoked_at IS NULL
        JOIN room_members sender ON sender.room_id = i.room_id AND sender.guest_id = i.inviter_guest_id
        JOIN room_seats seat ON seat.room_id = i.room_id AND seat.guest_id = i.inviter_guest_id
        JOIN guest_sessions inviter ON inviter.guest_id = i.inviter_guest_id AND inviter.revoked_at IS NULL
        WHERE i.target_guest_id = ? AND i.expires_at > ? AND host.is_system_account = 0
          AND (? IS NULL OR i.invite_id = ?)
          AND (i.offline_friendship_id IS NULL OR EXISTS (
              SELECT 1 FROM discord_offline_friends f WHERE f.friendship_id = i.offline_friendship_id
                  AND f.inviter = i.inviter_guest_id AND f.recipient = i.target_guest_id
          ))
          AND inviter.is_system_account = 0 AND sender.spectator = 0 AND r.status != 'closed'
          AND (r.status != 'open' OR EXISTS (SELECT 1 FROM room_lobby_leases l WHERE l.room_id = r.room_id AND l.expires_at > ?))
          AND NOT EXISTS (SELECT 1 FROM room_guest_admission a WHERE a.room_id = r.room_id AND a.guest_id = i.target_guest_id AND a.decision = 'ban')
          AND ((i.kind = 'watch' AND r.visibility = 'public') OR (i.kind = 'seat' AND r.status = 'open' AND EXISTS (
              SELECT 1 FROM room_seats claimable WHERE claimable.room_id = r.room_id
                AND (claimable.guest_id IS NULL OR claimable.guest_id = i.target_guest_id)
          )))
        ORDER BY (i.invite_id = ?) DESC, i.expires_at, i.invite_id LIMIT ?
    """, (guest_id, now, invite_id, invite_id, now, prioritize, _INVITE_LIMIT)).fetchall()
    return [dict(row) for row in rows]


def has_pending_notice(store: ServerStore, guest_id: str, notice: str) -> bool:
    """A link can only select a pending item from the authenticated player's inbox."""
    kind, _, key = notice.partition(":")
    if not _ID.fullmatch(key):
        return False
    with store._connection() as db:
        if kind == "invitation":
            return bool(_pending_invites(db, guest_id, _now().isoformat(), key))
        return kind == "friend-request" and any(
            row["id"] == key and row["status"] == "received"
            for row in profile_social.friends(db, guest_id, prioritize=key)
        )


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
    ready: dict[str, str | int] | None, body: _Presence,
) -> dict:
    return {
        "available": available, "invites": _pending_invites(connection, guest_id, now, prioritize=body.target_invite_id),
        **({"friends": profile_social.friends(connection, guest_id, body.target_friend_id)}
           if body.include_friends or body.target_friend_id else {}),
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
            return _presence_response(connection, guest_id, current.isoformat(), available, ready, body)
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
        return _presence_response(connection, guest_id, now, available, ready, body)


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


def _discord_candidates(
    store: ServerStore, connection: sqlite3.Connection, viewer: str, room: str, key: str | None = None,
) -> list[sqlite3.Row]:
    if not discord_presence.configured():
        return []
    rows = connection.execute("""
        SELECT f.* FROM discord_offline_friends f
        WHERE f.inviter = :viewer AND (:key IS NULL OR f.friendship_id = :key)
          AND EXISTS (SELECT 1 FROM rooms r WHERE r.room_id = :room AND r.status = 'open')
          AND NOT EXISTS (SELECT 1 FROM room_player_presence p WHERE p.guest_id = f.recipient AND p.expires_at > :now)
          AND NOT EXISTS (SELECT 1 FROM room_seats s WHERE s.room_id = :room AND s.guest_id = f.recipient)
          AND NOT EXISTS (SELECT 1 FROM room_guest_admission a WHERE a.room_id = :room
                          AND a.guest_id = f.recipient AND a.decision = 'ban')
        ORDER BY f.display_name COLLATE NOCASE, f.friendship_id
    """, {"now": _now().isoformat(), "viewer": viewer, "room": room, "key": key})
    eligible = []
    for row in rows:
        if store.discord_presence.online(row["recipient_id"]) is True:
            eligible.append(row)
            if len(eligible) == _PLAYER_LIMIT:
                break
    return eligible


def _verify_invite_session(connection: sqlite3.Connection, guest: str, token: str) -> None:
    try:
        require_session(connection, guest, token)
    except StoreForbidden as exc:
        raise HTTPException(401, "Session changed.") from exc


def _invitation_pair(connection: sqlite3.Connection, guest: str, key: str) -> sqlite3.Row | None:
    return connection.execute("""
        SELECT f.* FROM room_player_invites i JOIN discord_offline_friends f
            ON f.friendship_id = i.offline_friendship_id AND f.inviter = i.inviter_guest_id
               AND f.recipient = i.target_guest_id
        WHERE i.invite_id = ? AND i.target_guest_id = ? AND i.expires_at > ?
    """, (key, guest, _now().isoformat())).fetchone()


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
        offline = []
        if (kind != "seat" or show_readiness) and (kind != "watch" or room["visibility"] == "public"):
            offline = _discord_candidates(store, connection, guest_id, room_id)
    players = [
        {"id": row["id"], "display_name": row["display_name"],
         **({"friend": True} if row["friend"] else {}),
         **({"pod_ready": ready} if (ready := _pod_readiness(row)) else {})}
        for row in rows
    ]
    players.extend({"id": row["friendship_id"], "display_name": row["display_name"],
                    "offline": True, "discord_online": True, "friend": True} for row in offline)
    players.sort(key=lambda player: not player.get("friend"))
    return players[:_PLAYER_LIMIT]


def _require_open_seat(connection: sqlite3.Connection, room_id: str, status: str) -> None:
    if status != "open" or seat_for_join(connection, room_id) is None:
        raise HTTPException(409, "This room has no open seats.")


def _require_public_watch(visibility: str) -> None:
    if visibility != "public":
        raise HTTPException(403, "Only public tables can be watched.")


def _write_player_invite(
    connection: sqlite3.Connection, room_id: str, guest_id: str, target_id: str, kind: _Kind, current: datetime,
    *, preferred_seat: _Seat | None = None, offline: sqlite3.Row | None = None,
) -> bool:
    invite_id = uuid4().hex
    written = connection.execute("""
        INSERT INTO room_player_invites
            (invite_id, room_id, inviter_guest_id, target_guest_id, kind, expires_at, preferred_seat, offline_friendship_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(room_id, target_guest_id, kind) DO UPDATE SET
            invite_id = excluded.invite_id, inviter_guest_id = excluded.inviter_guest_id,
            expires_at = excluded.expires_at, preferred_seat = excluded.preferred_seat,
            offline_friendship_id = excluded.offline_friendship_id
        WHERE room_player_invites.expires_at <= ? OR NOT EXISTS (
            SELECT 1 FROM room_seats seat
            JOIN room_members member ON member.room_id = seat.room_id AND member.guest_id = seat.guest_id
            JOIN guest_sessions sender ON sender.guest_id = seat.guest_id
            WHERE seat.room_id = room_player_invites.room_id AND seat.guest_id = room_player_invites.inviter_guest_id
              AND member.spectator = 0 AND sender.revoked_at IS NULL
        )
    """, (invite_id, room_id, guest_id, target_id, kind, (current + _INVITE_TTL).isoformat(), preferred_seat,
          offline["friendship_id"] if offline else None, current.isoformat()))
    if written.rowcount == 1:
        note_lobby_action(connection, room_id, current)
        if offline:
            # The upsert may have cascaded an expired online invitation's pending notice.
            connection.execute("DELETE FROM discord_invite_queue WHERE invite_id = ?", (invite_id,))
            discord_social.enqueue(connection, invite_id, offline["friendship_id"], offline)
        else:
            discord_invites.enqueue(connection, invite_id, target_id)
        return True
    return False


def _invite_player(store: ServerStore, room_id: str, guest_id: str, player_id: str, kind: _Kind,
                   token: str) -> None:
    with store._connection() as connection:
        candidates = _discord_candidates(store, connection, guest_id, room_id, player_id)
        if candidates and not _seated_room(connection, room_id, guest_id):
            raise HTTPException(403, "Only seated players can invite players.")
    verified = discord_invites.require_members(store, candidates[0]) if candidates else None
    with store._connection(write=True) as connection:
        _verify_invite_session(connection, guest_id, token)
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
        if target and not verified:
            _write_player_invite(connection, room_id, guest_id, target["guest_id"], kind, current)
            return
        current_pair = _discord_candidates(store, connection, guest_id, room_id, player_id)
        if not current_pair or verified != (current_pair[0]["sender_id"], current_pair[0]["recipient_id"]):
            raise HTTPException(404, "An available player was not found.")
        pair = current_pair[0]
        _write_player_invite(connection, room_id, guest_id, pair["recipient"], kind, current, offline=pair)


def _manage_invite(store: ServerStore, guest_id: str, invite_id: str, token: str, *, accept: bool) -> dict:
    missing = HTTPException(404, "Room invitation not found.")
    if not _ID.fullmatch(invite_id):
        raise missing
    verified = None
    if accept:
        with store._connection() as connection:
            pair = _invitation_pair(connection, guest_id, invite_id)
        if pair:
            verified = discord_invites.require_members(store, pair)
    with store._connection(write=True) as connection:
        _verify_invite_session(connection, guest_id, token)
        now = _now().isoformat()
        invite = connection.execute("""
            SELECT room_id, inviter_guest_id, kind, preferred_seat, offline_friendship_id FROM room_player_invites
            WHERE invite_id = ? AND target_guest_id = ? AND expires_at > ?
        """, (invite_id, guest_id, now)).fetchone()
        if invite is None:
            raise missing
        if not accept:
            connection.execute("DELETE FROM room_player_invites WHERE invite_id = ?", (invite_id,))
            return {"dismissed": True}
        if invite["offline_friendship_id"]:
            pair = _invitation_pair(connection, guest_id, invite_id)
            if not pair or verified != (pair["sender_id"], pair["recipient_id"]):
                raise missing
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
        note_lobby_action(connection, room_id, lobby_time())
        if decision == "ban":
            target = connection.execute("SELECT guest_id FROM room_guest_admission WHERE request_id = ?", (request_id,)).fetchone()
            connection.execute("DELETE FROM room_members WHERE room_id = ? AND guest_id = ? AND spectator = 1",
                               (room_id, target["guest_id"]))
    return _room_view(store, room_id, guest_id)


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
        note_lobby_action(connection, room_id, lobby_time())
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

    memberships = discord_invites.MembershipLookup()

    @router.get("/me/discord-membership")
    async def discord_membership(
        request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        status = await asyncio.to_thread(memberships.status, runtime.store, guest["guest_id"])
        # Logout or a profile change during the Discord request invalidates this response.
        current = await asyncio.to_thread(_guest, request, runtime)
        if current["guest_id"] != guest["guest_id"]:
            raise HTTPException(401, "Session changed.")
        return _private({"status": status})

    @router.get("/me/discord-invites")
    async def discord_preference(guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        return _private(await asyncio.to_thread(discord_invites.preference, runtime.store, guest["guest_id"]))

    @router.put("/me/discord-invites", dependencies=write)
    async def set_discord_preference(
        body: discord_invites.Preference, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        return _private(await asyncio.to_thread(discord_invites.preference, runtime.store, guest["guest_id"], body.enabled))

    @router.get("/me/discord-social")
    async def social_settings(guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        return _private(await asyncio.to_thread(discord_social.preferences, runtime.store, guest["guest_id"]))

    @router.put("/me/discord-social", dependencies=write)
    async def set_social_settings(
        body: discord_social.Preferences, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        return _private(await asyncio.to_thread(discord_social.preferences, runtime.store, guest["guest_id"], body))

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
        room_id: str, body: _Invite, request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        await asyncio.to_thread(_invite_player, runtime.store, room_id, guest["guest_id"], body.player_id, body.kind, _bearer(request) or "")
        return _private({"invited": True})

    @router.post("/me/invites/{invite_id}/accept", dependencies=write)
    async def accept_invite(invite_id: str, request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        return _private(await asyncio.to_thread(_manage_invite, runtime.store, guest["guest_id"], invite_id, _bearer(request) or "", accept=True))

    @router.delete("/me/invites/{invite_id}", dependencies=write)
    async def dismiss_invite(invite_id: str, request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)) -> JSONResponse:
        return _private(await asyncio.to_thread(_manage_invite, runtime.store, guest["guest_id"], invite_id, _bearer(request) or "", accept=False))

    @router.put("/rooms/{room_id}/rule-zero", dependencies=write)
    async def update_rule_zero(
        room_id: _RoomId, body: _RuleZero, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> JSONResponse:
        return _private(await asyncio.to_thread(_update_room_rule_zero, runtime.store, room_id, guest["guest_id"], body))

    app.include_router(router)
