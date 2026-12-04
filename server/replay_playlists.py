"""Owner drafts and separately published replay playlist revisions."""

from __future__ import annotations

from collections.abc import Callable
import json
import secrets
import sqlite3
from typing import Annotated, Any
from uuid import uuid4

from pydantic import Field, StringConstraints

from .request_auth import StrictModel
from .store import ServerStore, StoreConflict, StoreNotFound, token_hash, utc_now


GameId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
ChapterId = Annotated[str, StringConstraints(pattern=r"^(?:(?:turn|stack)-[0-9]{1,12}|bookmark-[0-9a-f]{32})$")]
ShareToken = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{32}$")]


class PlaylistEntry(StrictModel):
    game_id: GameId
    chapter_id: ChapterId
    note: str = Field(max_length=800)


class PlaylistDraft(StrictModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    entries: list[PlaylistEntry] = Field(max_length=24)


class PlaylistUpdate(PlaylistDraft):
    revision: int = Field(ge=1)


class PlaylistRevision(StrictModel):
    revision: int = Field(ge=1)


class PlaylistShareLookup(StrictModel):
    token: ShareToken


def initialize_replay_playlists(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS replay_playlists (
            playlist_id TEXT PRIMARY KEY,
            owner_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            revision INTEGER NOT NULL CHECK (revision > 0),
            draft_json TEXT NOT NULL CHECK (json_valid(draft_json)),
            share_hash TEXT UNIQUE,
            shared_revision INTEGER,
            shared_json TEXT CHECK (shared_json IS NULL OR json_valid(shared_json)),
            updated_at TEXT NOT NULL,
            CHECK ((share_hash IS NULL AND shared_revision IS NULL AND shared_json IS NULL)
                OR (share_hash IS NOT NULL AND shared_revision IS NOT NULL AND shared_json IS NOT NULL))
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS replay_playlists_owner
        ON replay_playlists(owner_guest_id, updated_at DESC, playlist_id)
    """)


def list_drafts(store: ServerStore, guest_id: str) -> list[dict[str, Any]]:
    with store._connection() as connection:
        return [dict(row) for row in connection.execute("""
            SELECT playlist_id AS id, revision, shared_revision, json_extract(draft_json, '$.title') AS title
            FROM replay_playlists WHERE owner_guest_id=? ORDER BY updated_at DESC, playlist_id
        """, (guest_id,))]


def _draft_row(connection: sqlite3.Connection, guest_id: str, playlist_id: str) -> sqlite3.Row:
    row = connection.execute("""
        SELECT playlist_id, revision, shared_revision, draft_json FROM replay_playlists
        WHERE playlist_id=? AND owner_guest_id=?
    """, (playlist_id, guest_id)).fetchone()
    if row is None:
        raise StoreNotFound("Replay playlist not found.")
    return row


def _draft_view(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["playlist_id"], "revision": row["revision"], "shared_revision": row["shared_revision"],
            **json.loads(row["draft_json"])}


def read_draft(store: ServerStore, guest_id: str, playlist_id: str) -> dict[str, Any]:
    with store._connection() as connection:
        return _draft_view(_draft_row(connection, guest_id, playlist_id))


def _require_revision(row: sqlite3.Row, revision: int) -> None:
    if row["revision"] != revision:
        raise StoreConflict("This playlist changed. Reload it before editing or sharing.")


def save_draft(store: ServerStore, guest_id: str, document: dict[str, Any], *, playlist_id: str | None,
               revision: int, check_current: Callable[[], None]) -> dict[str, Any]:
    data = json.dumps(document, ensure_ascii=False)
    with store._connection(write=True) as connection:
        if playlist_id is None:
            playlist_id = uuid4().hex
            check_current()
            connection.execute("""
                INSERT INTO replay_playlists (playlist_id, owner_guest_id, revision, draft_json, updated_at)
                VALUES (?, ?, 1, ?, ?)
            """, (playlist_id, guest_id, data, utc_now()))
        else:
            _require_revision(_draft_row(connection, guest_id, playlist_id), revision)
            check_current()
            connection.execute("""
                UPDATE replay_playlists SET revision=revision+1, draft_json=?, updated_at=?
                WHERE playlist_id=? AND owner_guest_id=?
            """, (data, utc_now(), playlist_id, guest_id))
        return _draft_view(_draft_row(connection, guest_id, playlist_id))


def change_sharing(store: ServerStore, guest_id: str, playlist_id: str, revision: int,
                   published: dict[str, Any] | None, check_current: Callable[[], None]) -> dict[str, Any]:
    token = secrets.token_urlsafe(24) if published is not None else None
    with store._connection(write=True) as connection:
        _require_revision(_draft_row(connection, guest_id, playlist_id), revision)
        check_current()
        connection.execute("""
            UPDATE replay_playlists SET revision=revision+1, share_hash=?, shared_revision=?, shared_json=?,
                updated_at=? WHERE playlist_id=? AND owner_guest_id=?
        """, (token_hash(token) if token is not None else None, revision + 1 if token is not None else None,
              json.dumps(published, ensure_ascii=False) if published is not None else None,
              utc_now(), playlist_id, guest_id))
        return {"playlist": _draft_view(_draft_row(connection, guest_id, playlist_id)), "token": token}


def read_shared(store: ServerStore, token: str) -> dict[str, Any]:
    with store._connection() as connection:
        row = connection.execute("""
            SELECT shared_json FROM replay_playlists WHERE share_hash=?
        """, (token_hash(token),)).fetchone()
    if row is None:
        raise StoreNotFound("Shared replay playlist unavailable.")
    return json.loads(row["shared_json"])
