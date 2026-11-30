"""Private club membership, invitation links, and one-off game nights."""

from datetime import datetime, timedelta, timezone
import secrets
import sqlite3
from typing import Any, Literal
from uuid import uuid4

from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound, token_hash, utc_now


ClubRole = Literal["owner", "moderator", "member"]
MemberRole = Literal["member", "moderator"]
_INVITE_LIFETIME = timedelta(days=7)
_MANAGERS = ("owner", "moderator")

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS private_clubs (
        club_id TEXT PRIMARY KEY NOT NULL,
        owner_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
        name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS private_club_members (
        club_id TEXT NOT NULL REFERENCES private_clubs(club_id) ON DELETE CASCADE,
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        member_id TEXT NOT NULL UNIQUE,
        role TEXT NOT NULL CHECK (role IN ('member', 'moderator')),
        joined_at TEXT NOT NULL,
        PRIMARY KEY (club_id, guest_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS private_club_members_guest ON private_club_members(guest_id, club_id)",
    """
    CREATE TABLE IF NOT EXISTS private_club_invites (
        club_id TEXT PRIMARY KEY NOT NULL REFERENCES private_clubs(club_id) ON DELETE CASCADE,
        code_hash TEXT NOT NULL UNIQUE,
        expires_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS private_club_nights (
        night_id TEXT PRIMARY KEY NOT NULL,
        club_id TEXT NOT NULL REFERENCES private_clubs(club_id) ON DELETE CASCADE,
        created_by TEXT NOT NULL REFERENCES guest_sessions(guest_id),
        title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 100),
        starts_at TEXT NOT NULL,
        notes TEXT NOT NULL CHECK (length(notes) <= 500),
        cancelled_at TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS private_club_nights_schedule ON private_club_nights(club_id, starts_at, night_id)",
)


def initialize_clubs(connection: sqlite3.Connection) -> None:
    for statement in _SCHEMA:
        connection.execute(statement)


def _require_human(connection: sqlite3.Connection, guest_id: str) -> None:
    active = connection.execute(
        "SELECT 1 FROM guest_sessions WHERE guest_id=? AND revoked_at IS NULL AND is_system_account=0",
        (guest_id,),
    ).fetchone()
    if active is None:
        raise StoreForbidden("Clubs require a player account.")


_CLUBS_FOR_PLAYER = """
    SELECT c.club_id AS id, c.name, host.display_name AS owner_name,
           CASE WHEN c.owner_guest_id=:guest THEN 'owner' ELSE m.role END AS role
    FROM private_clubs c
    JOIN guest_sessions host ON host.guest_id=c.owner_guest_id
      AND host.revoked_at IS NULL AND host.is_system_account=0
    LEFT JOIN private_club_members m ON m.club_id=c.club_id AND m.guest_id=:guest
    WHERE (c.owner_guest_id=:guest OR m.guest_id IS NOT NULL)
"""


def _allowed_club(
    connection: sqlite3.Connection, club_id: str, guest_id: str, roles: tuple[ClubRole, ...] = (),
) -> sqlite3.Row:
    _require_human(connection, guest_id)
    row = connection.execute(
        _CLUBS_FOR_PLAYER + " AND c.club_id=:club", {"guest": guest_id, "club": club_id},
    ).fetchone()
    if row is None:
        raise StoreNotFound("Club not found.")
    if roles and row["role"] not in roles:
        raise StoreForbidden("Your club role cannot make this change.")
    return row


def list_clubs(store: ServerStore, guest_id: str) -> list[dict[str, Any]]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        _require_human(connection, guest_id)
        rows = connection.execute(_CLUBS_FOR_PLAYER + " ORDER BY c.name COLLATE NOCASE, c.club_id",
                                  {"guest": guest_id}).fetchall()
    return [{key: row[key] for key in ("id", "name", "role")} for row in rows]


def create_club(store: ServerStore, guest_id: str, name: str) -> str:
    club_id = uuid4().hex
    with store._connection(write=True) as connection:
        _require_human(connection, guest_id)
        connection.execute(
            "INSERT INTO private_clubs(club_id, owner_guest_id, name, created_at) VALUES (?, ?, ?, ?)",
            (club_id, guest_id, name, utc_now()),
        )
    return club_id


def club_detail(store: ServerStore, club_id: str, guest_id: str) -> dict[str, Any]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        club = _allowed_club(connection, club_id, guest_id)
        members = connection.execute("""
            SELECT m.member_id AS id, g.display_name, m.role
            FROM private_club_members m JOIN guest_sessions g ON g.guest_id=m.guest_id
            WHERE m.club_id=? AND g.revoked_at IS NULL AND g.is_system_account=0
            ORDER BY g.display_name COLLATE NOCASE, m.member_id
        """, (club_id,)).fetchall()
        nights = connection.execute("""
            SELECT night_id AS id, title, starts_at, notes, cancelled_at
            FROM private_club_nights WHERE club_id=? ORDER BY starts_at, night_id
        """, (club_id,)).fetchall()
        result = {
            "id": club["id"],
            "name": club["name"],
            "role": club["role"],
            "members": [{"id": None, "display_name": club["owner_name"], "role": "owner"}, *map(dict, members)],
            "nights": [dict(row) for row in nights],
        }
        if club["role"] == "owner":
            invite = connection.execute(
                "SELECT expires_at FROM private_club_invites WHERE club_id=? AND expires_at>?",
                (club_id, utc_now()),
            ).fetchone()
            result["invite_expires_at"] = invite["expires_at"] if invite else None
    return result


def create_invite(store: ServerStore, club_id: str, guest_id: str) -> dict[str, str]:
    code = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + _INVITE_LIFETIME).isoformat()
    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id, ("owner",))
        connection.execute("""
            INSERT INTO private_club_invites(club_id, code_hash, expires_at) VALUES (?, ?, ?)
            ON CONFLICT(club_id) DO UPDATE SET code_hash=excluded.code_hash, expires_at=excluded.expires_at
        """, (club_id, token_hash(code), expires_at))
    return {"code": code, "expires_at": expires_at}


def revoke_invite(store: ServerStore, club_id: str, guest_id: str) -> None:
    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id, ("owner",))
        connection.execute("DELETE FROM private_club_invites WHERE club_id=?", (club_id,))


def _club_invite(connection: sqlite3.Connection, guest_id: str, code: str) -> sqlite3.Row:
    _require_human(connection, guest_id)
    invite = connection.execute("""
        SELECT c.club_id, c.name, c.owner_guest_id
        FROM private_club_invites i JOIN private_clubs c ON c.club_id=i.club_id
        JOIN guest_sessions host ON host.guest_id=c.owner_guest_id
          AND host.revoked_at IS NULL AND host.is_system_account=0
        WHERE i.code_hash=? AND i.expires_at>?
    """, (token_hash(code), utc_now())).fetchone()
    if invite is None:
        raise StoreNotFound("This club invitation is unavailable.")
    return invite


def preview_invite(store: ServerStore, guest_id: str, code: str) -> dict[str, str]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        return {"name": _club_invite(connection, guest_id, code)["name"]}


def accept_invite(store: ServerStore, guest_id: str, code: str) -> str:
    with store._connection(write=True) as connection:
        invite = _club_invite(connection, guest_id, code)
        club_id = invite["club_id"]
        if invite["owner_guest_id"] != guest_id:
            joined = connection.execute("""
                INSERT INTO private_club_members(club_id, guest_id, member_id, role, joined_at)
                VALUES (?, ?, ?, 'member', ?)
                ON CONFLICT(club_id, guest_id) DO NOTHING
            """, (club_id, guest_id, uuid4().hex, utc_now())).rowcount
            if joined:
                connection.execute("DELETE FROM private_club_invites WHERE club_id=? AND code_hash=?",
                                   (club_id, token_hash(code)))
        return club_id


def change_member_role(store: ServerStore, club_id: str, guest_id: str, member_id: str, role: MemberRole) -> None:
    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id, ("owner",))
        changed = connection.execute("""
            UPDATE private_club_members SET role=? WHERE club_id=? AND member_id=?
              AND EXISTS (SELECT 1 FROM guest_sessions WHERE guest_id=private_club_members.guest_id
                          AND revoked_at IS NULL AND is_system_account=0)
        """, (role, club_id, member_id)).rowcount
        if not changed:
            raise StoreNotFound("Club member not found.")


def remove_member(store: ServerStore, club_id: str, guest_id: str, member_id: str) -> None:
    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id, ("owner",))
        removed = connection.execute("DELETE FROM private_club_members WHERE club_id=? AND member_id=?",
                                     (club_id, member_id)).rowcount
        if not removed:
            raise StoreNotFound("Club member not found.")


def leave_club(store: ServerStore, club_id: str, guest_id: str) -> None:
    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id, ("member", "moderator"))
        connection.execute("DELETE FROM private_club_members WHERE club_id=? AND guest_id=?", (club_id, guest_id))


def _active_night(connection: sqlite3.Connection, club_id: str, night_id: str) -> None:
    row = connection.execute(
        "SELECT cancelled_at FROM private_club_nights WHERE club_id=? AND night_id=?",
        (club_id, night_id),
    ).fetchone()
    if row is None:
        raise StoreNotFound("Game night not found.")
    if row["cancelled_at"] is not None:
        raise StoreConflict("This game night has already been cancelled.")


def save_game_night(
    store: ServerStore, club_id: str, guest_id: str, *, title: str, starts_at: str, notes: str,
    night_id: str | None = None,
) -> str:
    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id, _MANAGERS)
        if night_id is None:
            night_id = uuid4().hex
            connection.execute("""
                INSERT INTO private_club_nights(night_id, club_id, created_by, title, starts_at, notes)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (night_id, club_id, guest_id, title, starts_at, notes))
        else:
            _active_night(connection, club_id, night_id)
            connection.execute("""
                UPDATE private_club_nights SET title=?, starts_at=?, notes=? WHERE club_id=? AND night_id=?
            """, (title, starts_at, notes, club_id, night_id))
        return night_id


def cancel_game_night(store: ServerStore, club_id: str, guest_id: str, night_id: str) -> None:
    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id, _MANAGERS)
        changed = connection.execute("""
            UPDATE private_club_nights SET cancelled_at=COALESCE(cancelled_at, ?) WHERE club_id=? AND night_id=?
        """, (utc_now(), club_id, night_id)).rowcount
        if not changed:
            raise StoreNotFound("Game night not found.")
