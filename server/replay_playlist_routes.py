"""Ordered annotations over existing replay chapter authorization."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Path, Request

from quorune.rules.evidence import _capability_validation_snapshot

from .decision_bookmarks import decision_bookmarks_for_game
from .replay_chapters import replay_chapters
from .replay_clip_routes import ReplayClipRuntime, replay_chapter_access
from .replay_playlists import (
    PlaylistDraft, PlaylistEntry, PlaylistRevision, PlaylistShareLookup, PlaylistUpdate,
    change_sharing, list_drafts, read_draft, read_shared, save_draft,
)
from .request_auth import HEX_ID_32_PATTERN, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .spectator_admission import public_watch_target
from .spectator_delay import may_publish_public_spectator_result
from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound


_PlaylistId = Annotated[str, Path(pattern=HEX_ID_32_PATTERN)]
_StoreError = (StoreConflict, StoreForbidden, StoreNotFound)


@dataclass(frozen=True, slots=True)
class _VerifiedDraft:
    document: dict[str, Any]
    scopes: dict[str, dict[str, Any]]


def _public_release(store: ServerStore, game_id: str, revision: int, scope: dict[str, Any]) -> None:
    if scope["visibility"] != "public" or not may_publish_public_spectator_result(store, game_id, revision):
        raise StoreConflict("Share only chapters from completed public replays after their spectator release.")


def _resolve_draft(runtime: ReplayClipRuntime, guest_id: str, draft: PlaylistDraft,
                   *, for_sharing: bool = False) -> _VerifiedDraft:
    if for_sharing and (not draft.entries or any(entry.chapter_id.startswith("bookmark-") for entry in draft.entries)):
        raise StoreConflict("A shared playlist needs public replay chapters. Bookmarks are private.")
    scopes: dict[str, dict[str, Any]] = {}
    chapters: dict[str, dict[str, str]] = {}
    entries = []
    with _capability_validation_snapshot():
        for entry in draft.entries:
            game_id = entry.game_id
            if game_id not in scopes:
                scope = replay_chapter_access(runtime.store, game_id, guest_id)
                if for_sharing:
                    _public_release(runtime.store, game_id, scope["state_revision"], scope)
                scopes[game_id] = scope
                bookmarks = () if for_sharing else decision_bookmarks_for_game(runtime.store, guest_id, game_id)
                directory = runtime.records.game_directory(game_id)
                chapters[game_id] = {row["id"]: row["label"] for row in replay_chapters(directory, game_id, bookmarks)}
            label = chapters[game_id].get(entry.chapter_id)
            if label is None:
                raise StoreNotFound("A replay chapter is unavailable for your account.")
            entries.append({**entry.model_dump(), "label": label, "game_revision": scopes[game_id]["state_revision"]})
    return _VerifiedDraft({"title": draft.title, "entries": entries}, scopes)


def _check_current(store: ServerStore, guest_id: str, credential: str,
                   scopes: dict[str, dict[str, Any]], *, for_sharing: bool = False) -> None:
    if store.authenticate(credential)["guest_id"] != guest_id:
        raise StoreForbidden("Your replay playlist session changed.")
    for game_id, scope in scopes.items():
        current = replay_chapter_access(store, game_id, guest_id)
        if current != scope:
            raise StoreConflict("A replay changed while checking the playlist. Try again.")
        if for_sharing:
            _public_release(store, game_id, scope["state_revision"], current)


def _owner_display(store: ServerStore, guest_id: str, playlist: dict[str, Any]) -> dict[str, Any]:
    entries = []
    for entry in playlist["entries"]:
        current = _entry_access(store, guest_id, entry)
        if current and entry["chapter_id"].startswith("bookmark-"):
            bookmarks = decision_bookmarks_for_game(store, guest_id, entry["game_id"])
            current = any("bookmark-" + row["id"] == entry["chapter_id"] for row in bookmarks)
        item = {**entry, "available": current}
        if not current:
            del item["label"]
        entries.append(item)
    return {**playlist, "entries": entries}


def _entry_access(store: ServerStore, guest_id: str, entry: dict[str, Any]) -> bool:
    try:
        member = replay_chapter_access(store, entry["game_id"], guest_id)
        return member["state_revision"] == entry["game_revision"]
    except _StoreError:
        return False


def _shared_display(store: ServerStore, guest_id: str, snapshot: dict[str, Any]) -> dict[str, Any]:
    entries = []
    watch_controls = set()
    for entry in snapshot["entries"]:
        game_id, revision = entry["game_id"], entry["game_revision"]
        if entry["chapter_id"].startswith("bookmark-"):
            continue
        try:
            with store._connection() as connection:
                target = public_watch_target(connection, game_id, guest_id)
        except _StoreError:
            continue
        if ((target["status"], target["state_revision"]) != ("complete", revision)
                or not may_publish_public_spectator_result(store, game_id, revision)):
            continue
        if _entry_access(store, guest_id, entry):
            entries.append({"kind": "chapter", "game_id": game_id, "chapter_id": entry["chapter_id"],
                            "label": entry["label"], "note": entry["note"]})
        elif game_id not in watch_controls:
            entries.append({"kind": "watch", "game_id": game_id})
            watch_controls.add(game_id)
    if not entries:
        raise StoreNotFound("Shared replay playlist unavailable.")
    return {"title": snapshot["title"], "entries": entries}


def _chapter_operation(operation: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return operation()
    except _StoreError as exc:
        raise _translate_store_error(exc) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(409, "A saved replay could not be verified.") from exc


def _save(runtime: ReplayClipRuntime, guest_id: str, credential: str, body: PlaylistDraft,
          *, playlist_id: str | None = None, revision: int = 0) -> dict[str, Any]:
    if playlist_id is not None and read_draft(runtime.store, guest_id, playlist_id)["revision"] != revision:
        raise StoreConflict("This playlist changed. Reload it before editing or sharing.")
    resolved = _resolve_draft(runtime, guest_id, body)
    saved = save_draft(runtime.store, guest_id, resolved.document, playlist_id=playlist_id, revision=revision,
                       check_current=lambda: _check_current(runtime.store, guest_id, credential, resolved.scopes))
    return _owner_display(runtime.store, guest_id, saved)


def _publish(runtime: ReplayClipRuntime, guest_id: str, credential: str, playlist_id: str,
             revision: int) -> dict[str, Any]:
    current = read_draft(runtime.store, guest_id, playlist_id)
    if current["revision"] != revision:
        raise StoreConflict("This playlist changed. Reload it before sharing.")
    draft = PlaylistDraft(title=current["title"], entries=[PlaylistEntry(
        game_id=entry["game_id"], chapter_id=entry["chapter_id"], note=entry["note"],
    ) for entry in current["entries"]])
    resolved = _resolve_draft(runtime, guest_id, draft, for_sharing=True)
    if resolved.document["entries"] != current["entries"]:
        raise StoreConflict("A replay changed. Save the updated draft before sharing.")
    shared = change_sharing(runtime.store, guest_id, playlist_id, revision, resolved.document,
                            lambda: _check_current(runtime.store, guest_id, credential, resolved.scopes, for_sharing=True))
    shared["playlist"] = _owner_display(runtime.store, guest_id, shared["playlist"])
    return shared


def register_replay_playlist_routes(app: FastAPI) -> None:
    @app.get("/api/v1/me/replay-playlists")
    def list_playlists(guest: dict = Depends(_guest), runtime: ReplayClipRuntime = Depends(_runtime)) -> dict:
        return {"playlists": list_drafts(runtime.store, guest["guest_id"])}

    @app.post("/api/v1/me/replay-playlists", status_code=201, dependencies=[Depends(_csrf)])
    def create_playlist(body: PlaylistDraft, request: Request, guest: dict = Depends(_guest),
                        runtime: ReplayClipRuntime = Depends(_runtime)) -> dict:
        return _chapter_operation(lambda: _save(runtime, guest["guest_id"], _bearer(request) or "", body))

    @app.get("/api/v1/me/replay-playlists/{playlist_id}")
    def get_playlist(playlist_id: _PlaylistId, guest: dict = Depends(_guest),
                     runtime: ReplayClipRuntime = Depends(_runtime)) -> dict:
        guest_id = guest["guest_id"]
        return _chapter_operation(lambda: _owner_display(runtime.store, guest_id, read_draft(runtime.store, guest_id, playlist_id)))

    @app.put("/api/v1/me/replay-playlists/{playlist_id}", dependencies=[Depends(_csrf)])
    def update_playlist(playlist_id: _PlaylistId, body: PlaylistUpdate, request: Request, guest: dict = Depends(_guest),
                        runtime: ReplayClipRuntime = Depends(_runtime)) -> dict:
        return _chapter_operation(lambda: _save(runtime, guest["guest_id"], _bearer(request) or "", body,
                                                playlist_id=playlist_id, revision=body.revision))

    @app.post("/api/v1/me/replay-playlists/{playlist_id}/share", dependencies=[Depends(_csrf)])
    def publish_playlist(playlist_id: _PlaylistId, body: PlaylistRevision, request: Request, guest: dict = Depends(_guest),
                         runtime: ReplayClipRuntime = Depends(_runtime)) -> dict:
        return _chapter_operation(lambda: _publish(runtime, guest["guest_id"], _bearer(request) or "", playlist_id, body.revision))

    @app.delete("/api/v1/me/replay-playlists/{playlist_id}/share", dependencies=[Depends(_csrf)])
    def revoke_playlist(playlist_id: _PlaylistId, body: PlaylistRevision, request: Request, guest: dict = Depends(_guest),
                        runtime: ReplayClipRuntime = Depends(_runtime)) -> dict:
        guest_id = guest["guest_id"]

        def revoke() -> dict:
            revoked = change_sharing(runtime.store, guest_id, playlist_id, body.revision, None,
                                     lambda: _check_current(runtime.store, guest_id, _bearer(request) or "", {}))
            return _owner_display(runtime.store, guest_id, revoked["playlist"])

        return _chapter_operation(revoke)

    @app.post("/api/v1/replay-playlists/open-shared", dependencies=[Depends(_csrf)])
    def open_shared_playlist(body: PlaylistShareLookup, request: Request, guest: dict = Depends(_guest),
                             runtime: ReplayClipRuntime = Depends(_runtime)) -> dict:
        # The token travels in the body and never becomes an access-log URL.
        def open_shared() -> dict:
            result = _shared_display(runtime.store, guest["guest_id"], read_shared(runtime.store, body.token))
            _check_current(runtime.store, guest["guest_id"], _bearer(request) or "", {})
            read_shared(runtime.store, body.token)
            return result

        return _chapter_operation(open_shared)
