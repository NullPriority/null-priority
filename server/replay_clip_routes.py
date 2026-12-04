from __future__ import annotations

"""Authorized replay frame capture and non-delivering preview routes."""

import asyncio
from typing import Any, Protocol

from fastapi import Depends, FastAPI, HTTPException, Request, Response

from quorune import CardDatabase, DirectoryGamePersistence
from quorune.record_clip import project_replay_clip
from quorune.record_trust import RecordRulesMismatch

from .decision_bookmarks import decision_bookmarks_for_game
from .replay_chapters import replay_chapters
from .replay_clips import ReplayClipConsent, ReplayClipRequest
from .request_auth import RequestRuntime, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .spectator_delay import may_read_released_spectator_result
from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound


class ReplayClipRuntime(RequestRuntime, Protocol):
    @property
    def records(self) -> DirectoryGamePersistence: ...

    @property
    def replay_clip_lock(self) -> asyncio.Lock: ...

    def _database_for_game(self, game_id: str) -> CardDatabase: ...


def replay_chapter_access(store: ServerStore, game_id: str, guest_id: str) -> dict[str, Any]:
    member = store.game_summary(game_id, guest_id)
    if not may_read_released_spectator_result(store, game_id, guest_id, member):
        raise StoreConflict("The delayed replay is not available yet.")
    if member["status"] != "complete":
        raise StoreConflict("Replay chapters require a completed game")
    return member


def register_replay_clip_routes(app: FastAPI) -> None:
    @app.get("/api/v1/games/{game_id}/replay-chapters")
    async def list_replay_chapters(
        game_id: str, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ReplayClipRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        guest_id = guest["guest_id"]
        try:
            member = replay_chapter_access(runtime.store, game_id, guest_id)
            bookmarks = decision_bookmarks_for_game(runtime.store, guest_id, game_id)
            directory = runtime.records.game_directory(game_id)
            rows = await asyncio.to_thread(replay_chapters, directory, game_id, bookmarks)
            current = runtime.store.game_summary(game_id, guest_id)
            if (runtime.store.authenticate(_bearer(request) or "")["guest_id"] != guest_id
                    or (current["seat"], current["spectator"], current["status"])
                    != (member["seat"], member["spectator"], member["status"])):
                raise StoreForbidden("Game access changed while opening replay chapters")
            return {"chapters": rows, "spectator": member["spectator"], "public_table": member["visibility"] == "public"}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except RecordRulesMismatch as exc:
            raise HTTPException(409, "Original rules build required to open this replay.") from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(409, "The saved replay chapters are unavailable.") from exc

    @app.post("/api/v1/games/{game_id}/replay-clips", status_code=201, dependencies=[Depends(_csrf)])
    async def make_replay_clip(
        game_id: str,
        body: ReplayClipRequest,
        response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ReplayClipRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        guest_id = guest["guest_id"]
        try:
            member = runtime.store.game_summary(game_id, guest_id)
            if not may_read_released_spectator_result(runtime.store, game_id, guest_id, member):
                raise StoreConflict("The delayed replay is not available yet.")
            if member["status"] != "complete":
                raise StoreConflict("Replay clips require a completed game")
            if body.audience == "public_preview" and member["visibility"] != "public":
                raise StoreForbidden("An invite-only table cannot prepare a public preview")
            if body.audience != "self" and member["spectator"]:
                raise StoreForbidden("Only a seated pilot can prepare a shared replay preview")
            lock = runtime.replay_clip_lock
            if lock.locked():
                raise HTTPException(
                    503, "A replay preview is already rendering. Try again shortly.",
                    headers={"Cache-Control": "no-store"},
                )
            async with lock:
                directory = runtime.records.game_directory(game_id)
                catalog = await asyncio.to_thread(runtime._database_for_game, game_id)
                # Open a separate reader in the replay thread for the pinned catalog.
                def project() -> dict[str, Any]:
                    with CardDatabase(catalog.path) as cards:
                        cards.connection.execute("PRAGMA query_only=ON")
                        return project_replay_clip(
                            directory, cards, private_seat=member["seat"],
                            first_command=body.first_command, last_command=body.last_command,
                            rules_cache=runtime.records.rules_cache,
                        )
                worker = asyncio.create_task(asyncio.to_thread(project))
                try:
                    frames = await asyncio.shield(worker)
                except asyncio.CancelledError:
                    await asyncio.gather(worker, return_exceptions=True)
                    raise
            return runtime.store.new_replay_clip(game_id, guest_id, body, frames)
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(409, "The requested replay clip cannot be verified") from exc

    @app.get("/api/v1/replay-clips/{clip_id}")
    async def read_replay_clip(
        clip_id: str, response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ReplayClipRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        try:
            return runtime.store.replay_clip(clip_id, guest["guest_id"])
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/replay-clips/{clip_id}/consent", dependencies=[Depends(_csrf)])
    async def consent_replay_clip(
        clip_id: str, body: ReplayClipConsent, response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ReplayClipRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        try:
            return runtime.store.replay_clip(clip_id, guest["guest_id"], consent=body.consent)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/replay-clips/{clip_id}/dry-delivery", dependencies=[Depends(_csrf)])
    async def dry_run_replay_delivery(
        clip_id: str, response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ReplayClipRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        try:
            return runtime.store.replay_clip(clip_id, guest["guest_id"], dry=True)
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
