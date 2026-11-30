from __future__ import annotations

"""Discoverable profiles with explicit opt-out and viewer-private following."""

import asyncio
from collections.abc import Collection, Mapping
import re
import sqlite3
from typing import Annotated, Any, Protocol
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import Field

from .request_auth import RequestRuntime, StrictModel, _csrf, _guest, _runtime
from .store import ServerStore


_PUBLIC_ID = re.compile(r"[0-9a-f]{32}")
_SEARCH_LIMIT = 24
_FOLLOWING_LIMIT = 100
_COVERAGE_KEYS = ("analyzed_games", "pending_games", "unavailable_games")
_PROGRESSION_KEYS = ("level", "xp", "level_start_xp", "next_level_xp")

_PUBLIC_SELECT = """
    SELECT p.public_id, g.guest_id, g.display_name, f.followed_guest_id IS NOT NULL AS following
    FROM profile_social p
    JOIN guest_sessions g ON g.guest_id = p.guest_id
    LEFT JOIN profile_follows f ON f.followed_guest_id = p.guest_id AND f.follower_guest_id = ?
    WHERE p.is_public = 1 AND g.revoked_at IS NULL AND g.is_system_account = 0
"""


def initialize_profile_social(connection: sqlite3.Connection) -> None:
    """Install the social schema inside the caller's storage transaction."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS profile_social (
            guest_id TEXT PRIMARY KEY NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            public_id TEXT UNIQUE NOT NULL CHECK (length(public_id) = 32 AND public_id NOT GLOB '*[^0-9a-f]*'),
            is_public INTEGER NOT NULL CHECK (is_public IN (0, 1))
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS profile_follows (
            follower_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            followed_guest_id TEXT NOT NULL REFERENCES profile_social(guest_id) ON DELETE CASCADE,
            PRIMARY KEY (follower_guest_id, followed_guest_id),
            CHECK (follower_guest_id != followed_guest_id)
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS profile_public_directory ON profile_social(public_id) WHERE is_public = 1")
    connection.execute("CREATE INDEX IF NOT EXISTS profile_follows_target ON profile_follows(followed_guest_id)")
    connection.execute("""
        CREATE INDEX IF NOT EXISTS profile_directory_name
        ON guest_sessions(display_name COLLATE NOCASE, guest_id) WHERE revoked_at IS NULL
    """)
    connection.execute("""
        INSERT OR IGNORE INTO profile_social(guest_id, public_id, is_public)
        SELECT guest_id, lower(hex(randomblob(16))), 1 FROM guest_sessions WHERE revoked_at IS NULL
    """)
    connection.execute("""
        CREATE TRIGGER IF NOT EXISTS profile_default_discoverable AFTER INSERT ON guest_sessions
        WHEN NEW.revoked_at IS NULL BEGIN
            INSERT INTO profile_social(guest_id, public_id, is_public)
            VALUES (NEW.guest_id, lower(hex(randomblob(16))), 1);
        END
    """)


class _Metrics(Protocol):
    def activity(self, guest_id: str) -> Mapping[str, Any]: ...


class _Runtime(RequestRuntime, Protocol):
    profile_metrics: _Metrics


class _Visibility(StrictModel):
    public: bool = Field(strict=True)


def _private(data: dict) -> JSONResponse:
    return JSONResponse(data, headers={"Cache-Control": "private, no-store"})


def _not_found() -> HTTPException:
    return HTTPException(404, "Public profile not found.", headers={"Cache-Control": "private, no-store"})


def _public_row(connection: sqlite3.Connection, viewer: str, profile_id: str) -> sqlite3.Row:
    if not _PUBLIC_ID.fullmatch(profile_id):
        raise _not_found()
    row = connection.execute(_PUBLIC_SELECT + " AND p.public_id = ?", (viewer, profile_id)).fetchone()
    if row is None:
        raise _not_found()
    return row


def _summary(row: sqlite3.Row, viewer: str) -> dict:
    return {"id": row["public_id"], "display_name": row["display_name"], "following": bool(row["following"]),
            **({"mine": True} if row["guest_id"] == viewer else {})}


def _own_profile(connection: sqlite3.Connection, viewer: str) -> dict:
    row = connection.execute("""
        SELECT g.display_name, g.is_system_account, p.public_id, p.is_public
        FROM guest_sessions g LEFT JOIN profile_social p ON p.guest_id = g.guest_id
        WHERE g.guest_id = ? AND g.revoked_at IS NULL
    """, (viewer,)).fetchone()
    if row is None:
        raise _not_found()
    system_account = bool(row["is_system_account"])
    public = bool(row["is_public"]) and not system_account
    return {
        "id": row["public_id"] if public else None, "display_name": row["display_name"], "public": public,
        **({"system_account": True} if system_account else {}),
    }


def _community(store: ServerStore, viewer: str) -> dict:
    with store._connection() as connection:
        profile = _own_profile(connection, viewer)
        rows = connection.execute("""
            SELECT p.public_id, g.guest_id, g.display_name, 1 AS following
            FROM profile_follows f JOIN profile_social p ON p.guest_id = f.followed_guest_id
            JOIN guest_sessions g ON g.guest_id = p.guest_id
            WHERE f.follower_guest_id = ? AND p.is_public = 1 AND g.revoked_at IS NULL AND g.is_system_account = 0
            ORDER BY g.display_name COLLATE NOCASE, g.guest_id LIMIT ?
        """, (viewer, _FOLLOWING_LIMIT)).fetchall()
    return {"profile": profile, "following": [_summary(row, viewer) for row in rows]}


def _change_visibility(store: ServerStore, viewer: str, public: bool) -> dict:
    with store._connection(write=True) as connection:
        connection.execute("""
            INSERT INTO profile_social (guest_id, public_id, is_public) VALUES (?, ?, ?)
            ON CONFLICT(guest_id) DO UPDATE SET is_public = excluded.is_public
        """, (viewer, uuid4().hex, int(public)))
        return _own_profile(connection, viewer)


def _search(store: ServerStore, viewer: str, query: str) -> list[dict]:
    with store._connection() as connection:
        if query:
            prefix = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            # Read the indexed prefix in name order and skip hidden profiles.
            rows = connection.execute("""
                SELECT p.public_id, g.guest_id, g.display_name, f.followed_guest_id IS NOT NULL AS following
                FROM guest_sessions g INDEXED BY profile_directory_name
                CROSS JOIN profile_social p ON p.guest_id = g.guest_id AND p.is_public = 1
                LEFT JOIN profile_follows f ON f.followed_guest_id = g.guest_id AND f.follower_guest_id = ?
                WHERE g.revoked_at IS NULL AND g.is_system_account = 0 AND g.display_name LIKE ? ESCAPE '\\'
                ORDER BY g.display_name COLLATE NOCASE, g.guest_id LIMIT ?
            """, (viewer, prefix, _SEARCH_LIMIT)).fetchall()
        else:
            rows = connection.execute(_PUBLIC_SELECT + " ORDER BY p.public_id LIMIT ?",
                                      (viewer, _SEARCH_LIMIT)).fetchall()
    return [_summary(row, viewer) for row in rows]


def _change_follow(store: ServerStore, viewer: str, profile_id: str, following: bool) -> None:
    with store._connection(write=True) as connection:
        row = _public_row(connection, viewer, profile_id)
        target = row["guest_id"]
        if following:
            if target == viewer:
                raise HTTPException(409, "You cannot follow your own profile.")
            connection.execute("""
                INSERT OR IGNORE INTO profile_follows (follower_guest_id, followed_guest_id) VALUES (?, ?)
            """, (viewer, target))
        else:
            connection.execute("DELETE FROM profile_follows WHERE follower_guest_id = ? AND followed_guest_id = ?",
                               (viewer, target))


def _nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _public_activity(activity: Mapping[str, Any], metric_keys: Collection[str]) -> dict:
    totals = activity.get("totals")
    progression = activity.get("progression")
    totals = totals if isinstance(totals, Mapping) else {}
    progression = progression if isinstance(progression, Mapping) else {}
    return {
        **{key: activity[key] if _nonnegative_int(activity.get(key)) else 0 for key in _COVERAGE_KEYS},
        "totals": {key: totals[key] for key in metric_keys if _nonnegative_int(totals.get(key))},
        "progression": {key: progression[key] if _nonnegative_int(progression.get(key)) else 0
                        for key in _PROGRESSION_KEYS},
    }


def _detail(runtime: _Runtime, viewer: str, profile_id: str, metric_keys: Collection[str]) -> dict:
    with runtime.store._connection() as connection:
        owner = _public_row(connection, viewer, profile_id)["guest_id"]
    values = runtime.profile_metrics.activity(owner)
    activity = _public_activity(values, metric_keys)
    # Metrics can read records, so recheck consent after the expensive read.
    with runtime.store._connection() as connection:
        row = _public_row(connection, viewer, profile_id)
        if row["guest_id"] != owner:
            raise _not_found()
    return {"profile": _summary(row, viewer), "activity": activity}


def register_profile_social_routes(app: FastAPI, *, metric_keys: Collection[str] = ()) -> None:
    router = APIRouter(prefix="/api/v1")
    public_metric_keys = tuple(sorted(set(metric_keys)))
    write = [Depends(_csrf)]

    @router.get("/me/profile/community")
    async def community(guest: dict = Depends(_guest), runtime: _Runtime = Depends(_runtime)) -> JSONResponse:
        return _private(await asyncio.to_thread(_community, runtime.store, guest["guest_id"]))

    @router.patch("/me/profile/visibility", dependencies=write)
    async def visibility(
        body: _Visibility, guest: dict = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> JSONResponse:
        profile = await asyncio.to_thread(_change_visibility, runtime.store, guest["guest_id"], body.public)
        return _private({"profile": profile})

    @router.get("/profiles")
    async def profiles(
        q: Annotated[str, Query(max_length=40)] = "", guest: dict = Depends(_guest),
        runtime: _Runtime = Depends(_runtime),
    ) -> JSONResponse:
        rows = await asyncio.to_thread(_search, runtime.store, guest["guest_id"], q.strip())
        return _private({"profiles": rows})

    @router.get("/profiles/{profile_id}")
    async def detail(
        profile_id: str, guest: dict = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> JSONResponse:
        data = await asyncio.to_thread(_detail, runtime, guest["guest_id"], profile_id, public_metric_keys)
        return _private(data)

    @router.put("/profiles/{profile_id}/follow", dependencies=write)
    async def follow(
        profile_id: str, guest: dict = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> JSONResponse:
        await asyncio.to_thread(_change_follow, runtime.store, guest["guest_id"], profile_id, True)
        return _private({"following": True})

    @router.delete("/profiles/{profile_id}/follow", dependencies=write)
    async def unfollow(
        profile_id: str, guest: dict = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> JSONResponse:
        await asyncio.to_thread(_change_follow, runtime.store, guest["guest_id"], profile_id, False)
        return _private({"following": False})

    app.include_router(router)
