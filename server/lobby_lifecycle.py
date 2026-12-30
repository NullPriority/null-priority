from __future__ import annotations

"""Transactional lifetime and re-entry authority for browser lobbies."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import sqlite3
from typing import Literal, TypedDict
from uuid import uuid4

from . import site_controls


LOBBY_LEASE = timedelta(minutes=2)
LEASE_RENEWAL = timedelta(minutes=1)
REMOVAL_LIMIT = 3
APPROVAL_REQUIRED = {
    "code": "room_join_approval_requested",
    "message": "Join request sent. Try joining again after the host approves it.",
}
BANNED_MESSAGE = "The host has banned this player from this room."
ProxyPolicy = Literal["allowed", "ask_first", "disallowed"]


class RoomRuleZero(TypedDict):
    bracket: int | None
    proxy_policy: ProxyPolicy | None
    house_rules: str
    expected_minutes: int | None


def lobby_time() -> datetime:
    return datetime.now(timezone.utc)


def initialize_lobby_lifecycle(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_table_maps (
            room_id TEXT PRIMARY KEY REFERENCES rooms(room_id) ON DELETE CASCADE,
            environment TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_lobby_leases (
            room_id TEXT PRIMARY KEY REFERENCES rooms(room_id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS room_lobby_lease_expiry ON room_lobby_leases(expires_at)")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_guest_admission (
            room_id TEXT NOT NULL REFERENCES rooms(room_id) ON DELETE CASCADE,
            guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            removals INTEGER NOT NULL DEFAULT 0 CHECK (removals BETWEEN 0 AND 3),
            seat_token TEXT,
            request_id TEXT UNIQUE,
            decision TEXT CHECK (decision IN ('pending', 'permit_once', 'ban')),
            PRIMARY KEY (room_id, guest_id)
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_rule_zero (
            room_id TEXT PRIMARY KEY REFERENCES rooms(room_id) ON DELETE CASCADE,
            bracket INTEGER CHECK (bracket BETWEEN 1 AND 5),
            proxy_policy TEXT CHECK (proxy_policy IN ('allowed', 'ask_first', 'disallowed')),
            house_rules TEXT NOT NULL CHECK (length(house_rules) <= 500),
            expected_minutes INTEGER CHECK (expected_minutes BETWEEN 1 AND 720)
        )
    """)
    connection.execute("""
        INSERT OR IGNORE INTO room_lobby_leases(room_id, expires_at)
        SELECT room_id, ? FROM rooms WHERE status = 'open' AND game_id IS NULL
    """, ((lobby_time() + LOBBY_LEASE).isoformat(),))


def save_room_rule_zero(connection: sqlite3.Connection, room_id: str, checklist: RoomRuleZero) -> None:
    if not any(checklist.values()):
        connection.execute("DELETE FROM room_rule_zero WHERE room_id = ?", (room_id,))
        return
    connection.execute("""
        INSERT INTO room_rule_zero (room_id, bracket, proxy_policy, house_rules, expected_minutes)
        VALUES (:room_id, :bracket, :proxy_policy, :house_rules, :expected_minutes)
        ON CONFLICT(room_id) DO UPDATE SET bracket = excluded.bracket, proxy_policy = excluded.proxy_policy,
            house_rules = excluded.house_rules, expected_minutes = excluded.expected_minutes
    """, {"room_id": room_id, **checklist})


def open_lobby_lease(connection: sqlite3.Connection, room_id: str, now: datetime) -> None:
    connection.execute("INSERT INTO room_lobby_leases(room_id, expires_at) VALUES (?, ?)",
                       (room_id, (now + LOBBY_LEASE).isoformat()))


def note_lobby_action(connection: sqlite3.Connection, room_id: str, now: datetime) -> None:
    """An intentional player action, independent of the presence lease."""
    connection.execute("""
        UPDATE rooms SET updated_at=? WHERE room_id=? AND status='open' AND game_id IS NULL
    """, (now.isoformat(), room_id))


def close_expired_lobbies(connection: sqlite3.Connection, now: datetime) -> None:
    if site_controls.handoff_pending(connection):
        return
    policy = site_controls.idle_configuration(connection)
    cutoff = (now - timedelta(minutes=policy["lobby_idle_minutes"])).isoformat() if policy else None
    # An upgrade must not close a connected room retroactively. Only rooms
    # already open at first installation get the floor, never a new one on restart.
    activated = connection.execute("SELECT activated_at FROM idle_policy WHERE singleton=1").fetchone()[0] if policy else None
    expired = now.isoformat()
    connection.execute("""
        UPDATE rooms SET status = 'closed', updated_at = ?
        WHERE status = 'open' AND game_id IS NULL AND room_id IN (
            SELECT room_id FROM room_lobby_leases
        ) AND ((CASE WHEN created_at < ? THEN max(updated_at, ?) ELSE updated_at END) <= ? OR room_id IN (
            SELECT room_id FROM room_lobby_leases WHERE expires_at <= ?
        ))
    """, (expired, activated, activated, cutoff, expired))
    connection.execute("""
        DELETE FROM room_lobby_leases WHERE expires_at <= ? OR EXISTS (
            SELECT 1 FROM rooms WHERE rooms.room_id=room_lobby_leases.room_id AND status='closed'
        )
    """, (expired,))


def lobby_is_active(connection: sqlite3.Connection, room_id: str, now: datetime) -> bool:
    return connection.execute("SELECT 1 FROM room_lobby_leases WHERE room_id = ? AND expires_at > ?",
                              (room_id, now.isoformat())).fetchone() is not None


def refresh_lobby_lease(
    connection: sqlite3.Connection, room_id: str, guest_id: str, now: datetime, *, preparing: bool = False,
) -> None:
    from .personal_seats import delegated_seat

    delegated = delegated_seat(connection, room_id, guest_id) is not None
    renewed = connection.execute("""
        UPDATE room_lobby_leases SET expires_at = max(expires_at, ?)
        WHERE room_id = ? AND expires_at > ? AND (expires_at <= ? OR ?) AND EXISTS (
            SELECT 1 FROM rooms r
            WHERE r.room_id = ? AND r.status = 'open' AND r.game_id IS NULL AND (
                ? OR EXISTS (
                    SELECT 1 FROM room_seats s WHERE s.room_id = r.room_id AND s.guest_id = ?
                      AND NOT EXISTS (SELECT 1 FROM room_codex_seats b WHERE b.room_id = r.room_id AND b.seat = s.seat)
                )
                OR r.owner_guest_id = ? AND EXISTS (
                    SELECT 1 FROM room_members m WHERE m.room_id = r.room_id AND m.guest_id = r.owner_guest_id
                      AND m.spectator = 1
                )
            )
        )
    """, ((now + LOBBY_LEASE).isoformat(), room_id, now.isoformat(), (now + LEASE_RENEWAL).isoformat(),
          preparing, room_id, delegated, guest_id, guest_id))
    # A seated human can be waiting for the server to finish checking a deck
    # or opening the match, even when the configured idle interval is short.
    if preparing and renewed.rowcount:
        note_lobby_action(connection, room_id, now)


def close_lobby(connection: sqlite3.Connection, room_id: str, now: datetime) -> None:
    connection.execute("UPDATE rooms SET status = 'closed', updated_at = ? WHERE room_id = ? AND status = 'open' AND game_id IS NULL",
                       (now.isoformat(), room_id))
    connection.execute("DELETE FROM room_lobby_leases WHERE room_id = ?", (room_id,))


def admission_state(connection: sqlite3.Connection, room_id: str, guest_id: str) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM room_guest_admission WHERE room_id = ? AND guest_id = ?",
                              (room_id, guest_id)).fetchone()


def can_request_seat(connection: sqlite3.Connection, room_id: str, guest_id: str) -> bool:
    state = admission_state(connection, room_id, guest_id)
    if state is None or state["removals"] < REMOVAL_LIMIT or state["decision"] == "permit_once":
        return True
    if state["decision"] != "pending":
        connection.execute("UPDATE room_guest_admission SET request_id = ?, decision = 'pending' WHERE room_id = ? AND guest_id = ?",
                           (uuid4().hex, room_id, guest_id))
    return False


def is_room_banned(connection: sqlite3.Connection, room_id: str, guest_id: str) -> bool:
    state = admission_state(connection, room_id, guest_id)
    return state is not None and state["decision"] == "ban"


def record_admitted(connection: sqlite3.Connection, room_id: str, guest_id: str) -> None:
    connection.execute("""
        INSERT INTO room_guest_admission(room_id, guest_id, seat_token) VALUES (?, ?, ?)
        ON CONFLICT(room_id, guest_id) DO UPDATE SET
            seat_token = excluded.seat_token, request_id = NULL, decision = NULL
    """, (room_id, guest_id, uuid4().hex))


def record_removed(connection: sqlite3.Connection, room_id: str, guest_id: str) -> None:
    connection.execute("""
        INSERT INTO room_guest_admission(room_id, guest_id, removals) VALUES (?, ?, 1)
        ON CONFLICT(room_id, guest_id) DO UPDATE SET
            removals = MIN(room_guest_admission.removals + 1, ?), seat_token = NULL, request_id = NULL, decision = NULL
    """, (room_id, guest_id, REMOVAL_LIMIT))


def record_voluntary_departure(connection: sqlite3.Connection, room_id: str, guest_id: str) -> None:
    connection.execute("DELETE FROM room_guest_admission WHERE room_id = ? AND guest_id = ? AND decision IS NOT 'ban'",
                       (room_id, guest_id))


def removal_token(room_id: str, guest_id: str, joined_at: str, token: str | None) -> str:
    # Older memberships have a stable timestamp while new admissions use an incarnation nonce.
    return token or sha256(f"{room_id}:{guest_id}:{joined_at}".encode()).hexdigest()[:32]


def pending_join_requests(connection: sqlite3.Connection, room_id: str) -> list[dict]:
    rows = connection.execute("""
        SELECT a.request_id AS id, CASE WHEN g.is_system_account THEN 'Player' ELSE g.display_name END AS display_name
        FROM room_guest_admission a
        JOIN guest_sessions g ON g.guest_id = a.guest_id
        WHERE a.room_id = ? AND a.decision = 'pending' AND g.revoked_at IS NULL
        ORDER BY g.display_name COLLATE NOCASE, a.request_id LIMIT 40
    """, (room_id,)).fetchall()
    return [dict(row) for row in rows]


def decide_join_request(connection: sqlite3.Connection, room_id: str, request_id: str, decision: str) -> bool:
    return connection.execute("""
        UPDATE room_guest_admission SET decision = ?
        WHERE room_id = ? AND request_id = ? AND decision IN ('pending', ?)
    """, (decision, room_id, request_id, decision)).rowcount == 1
