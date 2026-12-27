from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
import uuid
from typing import Annotated, Literal, Protocol

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from pydantic import Field

from .account_identities import cancel_account_attempts
from .site_controls import controls
from .deck_artwork import erase_account_artwork
from .permissions import (
    BASIC_ROLE_ID, PERMISSIONS, PLAYER_PERMISSIONS, basic_permissions, bootstrap_admin,
    effective_permissions, role_permissions,
)
from .request_auth import HEX_ID_32_PATTERN, HexId32, RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, private_json
from .store import ServerStore, StoreForbidden, require_session, token_hash, utc_now


ACCOUNT_CONTROLS = {"admin.manage_roles", "account.read", "account.credentials", "account.delete"}
MATCH_CONTROLS = {"match.pause", "match.resume", "match.abandon"}


class _Hub(Protocol):
    def notify(self, game_id: str) -> None: ...


class _Runtime(RequestRuntime, Protocol):
    hub: _Hub


class SiteControlEdit(StrictModel):
    control: Literal["closed", "frozen"]
    enabled: bool


class RoleEdit(StrictModel):
    name: str = Field(min_length=1, max_length=60)
    permissions: set[str] = Field(max_length=len(PERMISSIONS))


class GrantEdit(StrictModel):
    guest_id: HexId32
    role_id: HexId32
    game_id: str | None = Field(default=None, max_length=80)
    enabled: bool = Field(strict=True)


def _require(
    connection: sqlite3.Connection, store: ServerStore, guest_id: str, permission: str, request: Request,
) -> None:
    try:
        require_session(connection, guest_id, _bearer(request) or "")
    except StoreForbidden as exc:
        raise HTTPException(401, str(exc)) from exc
    if permission not in effective_permissions(connection, store, guest_id):
        raise HTTPException(403, f"Permission required: {permission}")


def _revoke_credentials(connection: sqlite3.Connection, target: str, now: str) -> None:
    connection.execute("DELETE FROM guest_extra_sessions WHERE guest_id = ?", (target,))
    connection.execute("DELETE FROM discord_oauth_attempts WHERE link_guest_id = ?", (target,))
    cancel_account_attempts(connection, target)
    connection.execute(
        "UPDATE guest_sessions SET token_hash = ?, expires_at = ? WHERE guest_id = ?",
        (token_hash(secrets.token_urlsafe(32)), now, target),
    )


def _erase_account(connection: sqlite3.Connection, target: str, now: str) -> None:
    # The revoked row supplies the historical seat and room foreign keys.
    connection.execute("""
        UPDATE guest_sessions SET display_name = 'Deleted player', revoked_at = ?,
            created_at = ? WHERE guest_id = ?
    """, (now, now, target))
    connection.execute("""
        INSERT OR IGNORE INTO game_room_departures (game_id, guest_id)
        SELECT g.game_id, r.owner_guest_id FROM games g JOIN rooms r USING (room_id)
        WHERE r.owner_guest_id = ?
    """, (target,))
    connection.execute("""
        UPDATE rooms SET status = 'closed', invite_code_hash = lower(hex(randomblob(32))), updated_at = ?
        WHERE owner_guest_id = ? AND game_id IS NULL AND status = 'open'
    """, (now, target))
    connection.execute("""
        DELETE FROM room_lobby_leases
        WHERE room_id IN (SELECT room_id FROM rooms WHERE owner_guest_id = ? AND game_id IS NULL)
    """, (target,))
    for table, column in (
        ("guest_appearance_values", "guest_id"), ("guest_appearance", "guest_id"),
        ("guest_account_identities", "guest_id"), ("guest_discord_identities", "guest_id"),
        ("guest_table_settings", "guest_id"),
        ("profile_social", "guest_id"), ("profile_follows", "follower_guest_id"),
        ("profile_follows", "followed_guest_id"), ("profile_friendships", "first_guest_id"),
        ("profile_friendships", "second_guest_id"), ("game_response_times", "guest_id"),
        ("public_deck_follows", "guest_id"), ("public_deck_views", "guest_id"), ("public_deck_likes", "guest_id"),
        ("room_player_presence", "guest_id"), ("room_guest_admission", "guest_id"),
        ("room_player_invites", "target_guest_id"), ("room_player_invites", "inviter_guest_id"),
        ("saved_playgroup_members", "guest_id"), ("saved_playgroups", "owner_guest_id"),
        ("game_spectator_requests", "guest_id"), ("game_spectator_shares", "viewer_id"),
        ("game_spectator_shares", "occupant_id"), ("public_game_recap_decks", "guest_id"),
        ("decision_bookmarks", "guest_id"), ("replay_playlists", "owner_guest_id"),
        ("access_grants", "guest_id"), ("room_members", "guest_id"),
    ):
        connection.execute(f"DELETE FROM {table} WHERE {column} = ?", (target,))
    connection.execute("""
        DELETE FROM replay_clip_drafts WHERE author_guest_id = ?
          OR clip_id IN (SELECT clip_id FROM replay_clip_consents WHERE guest_id = ?)
    """, (target, target))
    connection.execute("""
        UPDATE room_seats SET guest_id = NULL, deck_id = NULL, ready = 0
        WHERE guest_id = ? AND room_id IN (SELECT room_id FROM rooms WHERE game_id IS NULL)
    """, (target,))
    # Practice rooms retain their historical classification and a minimal setup.
    connection.execute("""
        DELETE FROM practice_setups WHERE owner_guest_id = ?
          AND NOT EXISTS (SELECT 1 FROM practice_rooms WHERE setup_id = practice_setups.setup_id)
    """, (target,))
    connection.execute("""
        UPDATE practice_setups SET name = 'Deleted player', definition_json = '{}'
        WHERE owner_guest_id = ?
    """, (target,))
    for table in ("deck_share_links", "deck_primers"):
        connection.execute(f"""
            DELETE FROM {table} WHERE deck_id IN (SELECT deck_id FROM decks WHERE owner_guest_id = ?)
        """, (target,))
    connection.execute("""
        DELETE FROM decks WHERE owner_guest_id = ?
          AND NOT EXISTS (SELECT 1 FROM room_seats WHERE room_seats.deck_id = decks.deck_id)
          AND NOT EXISTS (SELECT 1 FROM practice_setups WHERE source_deck_id = decks.deck_id)
    """, (target,))
    connection.execute("""
        UPDATE decks SET name = 'Deleted player', library_public = 0, preflight_json = '{}',
            library_removed_at = COALESCE(library_removed_at, ?),
            definition_json = CASE WHEN json_valid(definition_json)
                THEN json_set(json_remove(definition_json, '$.source', '$.metadata'), '$.name', 'Deleted player')
                ELSE '{}' END
        WHERE owner_guest_id = ?
    """, (now, target))
    if any(row["name"] == "deck_artwork" for row in connection.execute("PRAGMA database_list")):
        erase_account_artwork(connection, target)


def my_permissions(
    game_id: Annotated[str | None, Query(max_length=80)] = None,
    guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    with runtime.store._connection() as connection:
        actor = guest["guest_id"]
        keys = effective_permissions(connection, runtime.store, actor, game_id)
        has_match_roles = connection.execute(
            """
            SELECT 1 FROM access_grants a JOIN access_roles r USING (role_id)
            JOIN json_each(r.permissions_json) p JOIN games g ON g.game_id = a.game_scope
            WHERE a.guest_id = ? AND g.status IN ('active', 'paused')
                AND p.value IN ('match.pause', 'match.resume', 'match.abandon') LIMIT 1
            """, (actor,),
        ).fetchone() is not None
        return {"permissions": sorted(keys), "has_match_roles": has_match_roles}


def admin_dashboard(request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
    from .admin_dashboard import dashboard

    store = runtime.store
    with store._connection() as db:
        for permission in ("admin.manage_roles", "account.read"):
            _require(db, store, guest["guest_id"], permission, request)
        data = dashboard(db, request.app.state.runtime.settings.game_root)
        data["controls"] = controls(db)
    return private_json(data)


def admin_analytics(
    request: Request, player: Annotated[str | None, Query(pattern=HEX_ID_32_PATTERN)] = None,
    guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
):
    from .admin_analytics import analytics, player_statistics

    with runtime.store._connection() as db:
        db.execute("BEGIN")
        for permission in ("admin.manage_roles", "account.read"):
            _require(db, runtime.store, guest["guest_id"], permission, request)
        if player is None:
            data = analytics(db)
        else:
            data = player_statistics(db, player).get(player)
            if data is None:
                raise HTTPException(404, "Player not found")
    return private_json(data)


async def site_controls(
    body: SiteControlEdit, request: Request, guest: dict = Depends(_guest),
) -> dict:
    runtime = request.app.state.runtime
    store = runtime.store
    async with runtime.site_control_lock:
        with store._connection(write=True) as db:
            for permission in ("admin.manage_roles", "account.read", "match.pause" if body.enabled else "match.resume"):
                _require(db, store, guest["guest_id"], permission, request)
            statement = ("UPDATE site_controls SET closed=?" if body.control == "closed"
                         else "UPDATE site_controls SET frozen=?")
            db.execute(statement, (body.enabled,))
            state = controls(db)
            games = db.execute("SELECT game_id, status FROM games WHERE status IN ('active','paused')").fetchall()
        # Commit the gate before touching actors. Never hold SQLite across an await.
        failed = []
        if body.control == "frozen":
            for game_id, status in games:
                try:
                    if body.enabled:
                        runtime.rewinds.hold(game_id)
                    if body.enabled and status == "active":
                        actor = await runtime.actor(game_id)
                        await actor.pause("The administrator has paused all matches.")
                except Exception:
                    # Continue with independent tables. An idempotent retry picks up stragglers.
                    failed.append(game_id)
                finally:
                    runtime.hub.notify(game_id)
        return {"controls": state, "failed": failed}


def _admin_overview(
    query: Annotated[str, Query(max_length=80)] = "",
    profile: Annotated[str | None, Query(pattern=HEX_ID_32_PATTERN)] = None,
    guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    store = runtime.store
    actor = guest["guest_id"]
    with store._connection() as connection:
        keys = effective_permissions(connection, store, actor)
        if not keys.intersection(ACCOUNT_CONTROLS | MATCH_CONTROLS):
            raise HTTPException(403, "Administration access required")
        if profile is not None and not {"account.read", "admin.manage_roles"} <= keys:
            raise HTTPException(403, "Dashboard access required")
        accounts = []
        if keys.intersection(ACCOUNT_CONTROLS):
            accounts = [dict(row) for row in connection.execute("""
                SELECT guest_id, display_name,
                       EXISTS(SELECT 1 FROM guest_discord_identities d WHERE d.guest_id = g.guest_id) AS discord_linked
                FROM guest_sessions g
                WHERE revoked_at IS NULL AND is_system_account = 0
                  AND (? IS NULL OR guest_id = (SELECT guest_id FROM profile_social WHERE public_id = ?))
                  AND (instr(lower(display_name), lower(?)) > 0 OR guest_id = ?)
                ORDER BY display_name COLLATE NOCASE, guest_id LIMIT 60
            """, (profile, profile, query.strip(), query.strip()))]
            for account in accounts:
                account["discord_linked"] = bool(account["discord_linked"])
                account["bootstrap"] = bootstrap_admin(connection, store, account["guest_id"])
        roles = []
        if "admin.manage_roles" in keys:
            roles = [{"role_id": row["role_id"], "name": row["name"],
                      "permissions": role_permissions(row["permissions_json"])}
                     for row in connection.execute("SELECT * FROM access_roles ORDER BY name")]
            roles.insert(0, {"role_id": BASIC_ROLE_ID, "name": "Basic", "implicit": True,
                             "permissions": sorted(basic_permissions(connection))})
        return {"accounts": accounts, "roles": roles, "permissions": [
            {"key": key, "label": label, "match_scope": scoped, "player": key in PLAYER_PERMISSIONS}
            for key, (label, scoped) in PERMISSIONS.items()
        ]}


def _admin_matches(
    guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    store = runtime.store
    actor = guest["guest_id"]
    with store._connection() as connection:
        keys = effective_permissions(connection, store, actor)
        if keys.intersection(MATCH_CONTROLS):
            rows = connection.execute("""
                SELECT game_id, status FROM games WHERE status IN ('active', 'paused')
                ORDER BY updated_at DESC, game_id LIMIT 60
            """).fetchall()
        else:
            rows = connection.execute("""
                SELECT DISTINCT g.game_id, g.status, g.updated_at FROM games g
                JOIN access_grants a ON a.game_scope = g.game_id
                JOIN access_roles r USING (role_id)
                JOIN json_each(r.permissions_json) p
                WHERE a.guest_id = ? AND g.status IN ('active', 'paused')
                  AND p.value IN ('match.pause', 'match.resume', 'match.abandon')
                ORDER BY g.updated_at DESC, g.game_id LIMIT 60
            """, (actor,)).fetchall()
            if not rows:
                raise HTTPException(403, "Match administration access required")
        return {"games": [{"game_id": row["game_id"], "status": row["status"]} for row in rows]}


def _admin_read_match(
    game_id: str, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    store = runtime.store
    with store._connection() as connection:
        keys = effective_permissions(connection, store, guest["guest_id"], game_id)
        match_controls = keys.intersection(MATCH_CONTROLS)
        if not match_controls:
            raise HTTPException(403, "Match administration access required")
        game = connection.execute("SELECT game_id, status FROM games WHERE game_id = ?", (game_id,)).fetchone()
        if game is None:
            raise HTTPException(404, "Match not found")
        return {"game": dict(game), "permissions": sorted(match_controls)}


def _admin_edit_role(
    role_id: str, body: RoleEdit, request: Request, guest: dict = Depends(_guest),
    runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    name = body.name.strip()
    if not name or not body.permissions <= PERMISSIONS.keys():
        raise HTTPException(422, "Enter a valid name and supported permissions")
    # Delegated role managers may distribute only rights they already hold.
    with runtime.store._connection(write=True) as connection:
        actor = guest["guest_id"]
        _require(connection, runtime.store, actor, "admin.manage_roles", request)
        keys = effective_permissions(connection, runtime.store, actor)
        if role_id == BASIC_ROLE_ID:
            if name != "Basic" or not body.permissions <= PLAYER_PERMISSIONS.keys():
                raise HTTPException(422, "Basic only accepts player permissions and cannot be renamed")
            if not (body.permissions | basic_permissions(connection)) <= keys:
                raise HTTPException(403, "You can only manage permissions you hold")
            connection.execute("UPDATE basic_role SET permissions_json=? WHERE singleton=1",
                               (json.dumps(sorted(body.permissions)),))
            return {"role_id": BASIC_ROLE_ID}
        if name.casefold() == "basic" and not connection.execute(
            "SELECT 1 FROM access_roles WHERE role_id=? AND name='Basic' COLLATE NOCASE", (role_id,)
        ).fetchone():
            raise HTTPException(409, "Basic is the default role for every player")
        if not body.permissions <= keys:
            raise HTTPException(403, "You can only grant permissions you hold")
        role = connection.execute("SELECT permissions_json FROM access_roles WHERE role_id = ?", (role_id,)).fetchone()
        if role and not set(role_permissions(role[0])) <= keys:
            raise HTTPException(403, "This role holds permissions you cannot manage")
        if not role and role_id != "new":
            raise HTTPException(404, "Role not found")
        role_id = uuid.uuid4().hex if role_id == "new" else role_id
        try:
            connection.execute("""
                INSERT INTO access_roles VALUES (?, ?, ?)
                ON CONFLICT(role_id) DO UPDATE SET name = excluded.name, permissions_json = excluded.permissions_json
            """, (role_id, name, json.dumps(sorted(body.permissions))))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "A role with that name already exists") from exc
    return {"role_id": role_id}


def _admin_remove_role(
    role_id: str, request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    store = runtime.store
    with store._connection(write=True) as connection:
        actor = guest["guest_id"]
        _require(connection, store, actor, "admin.manage_roles", request)
        role = connection.execute("SELECT permissions_json FROM access_roles WHERE role_id = ?", (role_id,)).fetchone()
        if role_id == BASIC_ROLE_ID:
            raise HTTPException(403, "The default player role cannot be deleted")
        if role is None:
            raise HTTPException(404, "Role not found")
        if not set(role_permissions(role[0])) <= effective_permissions(connection, store, actor):
            raise HTTPException(403, "This role holds permissions you cannot manage")
        connection.execute("DELETE FROM access_roles WHERE role_id = ?", (role_id,))
    return {"ok": True}


def _admin_read_grants(
    account_id: str, request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    with runtime.store._connection() as connection:
        _require(connection, runtime.store, guest["guest_id"], "admin.manage_roles", request)
        rows = connection.execute(
            "SELECT role_id, NULLIF(game_scope, '') AS game_id FROM access_grants WHERE guest_id = ?",
            (account_id,),
        )
        return {"grants": [dict(row) for row in rows]}


def _admin_edit_grant(
    body: GrantEdit, request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
) -> dict:
    store = runtime.store
    scope = body.game_id or ""
    with store._connection(write=True) as connection:
        actor = guest["guest_id"]
        _require(connection, store, actor, "admin.manage_roles", request)
        role = connection.execute("SELECT permissions_json FROM access_roles WHERE role_id = ?", (body.role_id,)).fetchone()
        target = connection.execute(
            "SELECT 1 FROM guest_sessions WHERE guest_id = ? AND revoked_at IS NULL AND is_system_account = 0",
            (body.guest_id,),
        ).fetchone()
        if role is None or target is None:
            raise HTTPException(404, "Role or account not found")
        keys = set(role_permissions(role[0]))
        if not keys <= effective_permissions(connection, store, actor):
            raise HTTPException(403, "You can only grant permissions you hold")
        if scope and body.enabled:
            if not any(PERMISSIONS[key][1] for key in keys):
                raise HTTPException(422, "This role has no match permissions")
            if not connection.execute("SELECT 1 FROM games WHERE game_id = ?", (scope,)).fetchone():
                raise HTTPException(404, "Match not found")
        identity = (body.guest_id, body.role_id, scope)
        if body.enabled:
            connection.execute("INSERT OR IGNORE INTO access_grants VALUES (?, ?, ?)", identity)
        else:
            connection.execute("DELETE FROM access_grants WHERE guest_id = ? AND role_id = ? AND game_scope = ?", identity)
    return {"enabled": body.enabled}


def _change_account(store: ServerStore, actor: str, account_id: str, action: str, request: Request) -> list[str]:
    attach_artwork = action == "delete" and store.path.with_name("deck-artwork.sqlite3").is_file()
    with store._connection(write=True, attach_artwork=attach_artwork) as connection:
        permission = "account.delete" if action == "delete" else "account.credentials"
        _require(connection, store, actor, permission, request)
        if not connection.execute(
            "SELECT 1 FROM guest_sessions WHERE guest_id = ? AND revoked_at IS NULL AND is_system_account = 0",
            (account_id,),
        ).fetchone():
            raise HTTPException(404, "Account not found")
        if bootstrap_admin(connection, store, account_id) and actor != account_id:
            raise HTTPException(403, "The bootstrap administrator is protected")
        if action == "delete" and store.admin_guest_id == account_id:
            raise HTTPException(409, "Transfer bootstrap administration before deleting this account")
        game_ids = [row["game_id"] for row in connection.execute("""
            SELECT g.game_id FROM room_members m JOIN games g USING (room_id)
            WHERE m.guest_id = ?
        """, (account_id,))]
        now = utc_now()
        _revoke_credentials(connection, account_id, now)
        if action == "delete":
            _erase_account(connection, account_id, now)
    return game_ids


async def _administer_account(
    account_id: str, action: Literal["revoke-sessions", "delete"], request: Request,
    guest: dict = Depends(_guest), runtime: _Runtime = Depends(_runtime),
) -> dict:
    game_ids = await asyncio.to_thread(_change_account, runtime.store, guest["guest_id"], account_id, action, request)
    for game_id in game_ids:
        runtime.hub.notify(game_id)
    return {"ok": True}


def register_user_admin_routes(app: FastAPI) -> None:
    router = APIRouter(prefix="/api/v1/admin")

    app.get("/api/v1/me/permissions")(my_permissions)
    router.get("/dashboard")(admin_dashboard)
    router.get("/analytics")(admin_analytics)
    router.put("/site-controls", dependencies=[Depends(_csrf)])(site_controls)

    router.get("")(_admin_overview)
    router.get("/matches")(_admin_matches)
    router.get("/matches/{game_id}")(_admin_read_match)
    router.put("/roles/{role_id}", dependencies=[Depends(_csrf)])(_admin_edit_role)
    router.delete("/roles/{role_id}", dependencies=[Depends(_csrf)])(_admin_remove_role)
    router.get("/accounts/{account_id}/grants")(_admin_read_grants)
    router.put("/grants", dependencies=[Depends(_csrf)])(_admin_edit_grant)
    router.post("/accounts/{account_id}/{action}", dependencies=[Depends(_csrf)])(_administer_account)

    app.include_router(router)
