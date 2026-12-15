from __future__ import annotations

"""Application authorization. Game membership and private projections stay separate."""

import json
import sqlite3
from typing import TYPE_CHECKING

from fastapi import HTTPException

from .store import StoreForbidden, require_session

if TYPE_CHECKING:
    from .store import ServerStore

PERMISSIONS = {
    "admin.manage_roles": ("Manage roles and grants", False),
    "artwork.manage_templates": ("Manage and publish artwork template previews", False),
    "account.read": ("Find user accounts", False),
    "account.credentials": ("Rotate account credentials and revoke sessions", False),
    "account.delete": ("Delete user accounts", False),
    "match.pause": ("Pause matches", True),
    "match.performance": ("View game performance profiles (requires role management)", False),
    "match.resume": ("Resume matches", True),
    "match.abandon": ("Force-abandon matches", True),
    "match.codex": ("Configure and start Codex seats", False),
    "deck.codex_review": ("Request Codex deck reviews", False),
    "deck.codex_primer": ("Generate deck primers with Codex", False),
    "deck.codex_artwork": ("Generate artwork with Codex", False),
    "deck.artwork_unlimited": ("Queue artwork without the pending-render limit", False),
}


def initialize_permissions(connection: sqlite3.Connection) -> None:
    from .admin_dashboard import initialize_dashboard
    initialize_dashboard(connection)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS access_roles (
            role_id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            permissions_json TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS access_grants (
            guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
            role_id TEXT NOT NULL REFERENCES access_roles(role_id) ON DELETE CASCADE,
            game_scope TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (guest_id, role_id, game_scope)
        )
    """)


def bootstrap_admin(connection: sqlite3.Connection, store: ServerStore, guest_id: str) -> bool:
    return store.admin_guest_id == guest_id and connection.execute("""
        SELECT 1 FROM guest_sessions g JOIN guest_discord_identities d USING (guest_id)
        WHERE g.guest_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
    """, (guest_id,)).fetchone() is not None


def effective_permissions(
    connection: sqlite3.Connection, store: ServerStore, guest_id: str, game_id: str | None = None,
) -> set[str]:
    if bootstrap_admin(connection, store, guest_id):
        return set(PERMISSIONS)
    rows = connection.execute("""
        SELECT r.permissions_json, a.game_scope FROM access_grants a
        JOIN access_roles r USING (role_id)
        JOIN guest_sessions g USING (guest_id)
        WHERE a.guest_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0 AND a.game_scope IN ('', ?)
    """, (guest_id, game_id or ""))
    return {
        key for row in rows for key in role_permissions(row["permissions_json"])
        if key in PERMISSIONS and (not row["game_scope"] or PERMISSIONS[key][1])
    }


def role_permissions(value: str) -> list[str]:
    return json.loads(value)


def has_permission(
    store: ServerStore, guest_id: str, permission: str, *, game_id: str | None = None,
) -> bool:
    with store._connection() as connection:
        return permission in effective_permissions(connection, store, guest_id, game_id)


def require_live_permission(
    store: ServerStore, guest_id: str, token: str, permission: str, *, game_id: str | None = None,
) -> None:
    require_live_permissions(store, guest_id, token, permission, game_id=game_id)


def require_live_permissions(
    store: ServerStore, guest_id: str, token: str, *permissions: str, game_id: str | None = None,
) -> None:
    with store._connection() as connection:
        connection.execute("BEGIN")
        try:
            require_session(connection, guest_id, token)
        except StoreForbidden as exc:
            raise HTTPException(401, str(exc)) from exc
        allowed = effective_permissions(connection, store, guest_id, game_id)
        for permission in permissions:
            if permission not in allowed:
                raise HTTPException(403, f"Permission required: {permission}")
