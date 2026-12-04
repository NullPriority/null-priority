"""Signed-in public recap reads and authorized table publication controls."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Protocol

from fastapi import Depends, FastAPI, HTTPException, Path, Request, Response
from pydantic import Field, StringConstraints

from .game_recaps import RecapHighlights, read_public_recap, recap_settings, recap_snapshot, write_recap_deck, write_recap_publication
from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound


class _EventReader(Protocol):
    async def public_events(self, *, before: int | None, limit: int, newest: bool) -> dict[str, Any]: ...


class RecapRuntime(RequestRuntime, Protocol):
    async def actor(self, game_id: str) -> _EventReader: ...
    async def game_summary(self, game_id: str, guest_id: str) -> dict[str, Any]: ...


class RecapPublication(StrictModel):
    revision: int = Field(ge=0, strict=True)
    published: bool = Field(strict=True)


class RecapDeckApproval(StrictModel):
    revision: int = Field(ge=0, strict=True)
    deck_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | None


_GameId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
_StoreError = (StoreNotFound, StoreForbidden, StoreConflict)


async def _public_story(runtime: RecapRuntime, game_id: str, guest_id: str, revision: int) -> dict[str, Any]:
    lifecycle = await runtime.game_summary(game_id, guest_id)
    if lifecycle.get("state_revision") != revision:
        raise StoreConflict("This match changed. Reload its recap settings.")
    actor = await runtime.actor(game_id)
    highlights = RecapHighlights()
    before = None
    while True:
        page = await actor.public_events(before=before, newest=True, limit=200)
        highlights.observe(page["events"])
        if not page["has_more"]:
            break
        cursor = page["next_before"]
        if type(cursor) is not int or cursor < 1 or (before is not None and cursor >= before):
            raise StoreConflict("The match history did not load in order.")
        before = cursor
    return recap_snapshot(lifecycle, highlights)


def register_game_recap_routes(
    app: FastAPI,
    *,
    may_release_public_result: Callable[[ServerStore, str, int], bool] | None = None,
) -> None:
    @app.get("/api/v1/games/{game_id}/recap")
    def read_recap(game_id: _GameId, response: Response, _viewer: dict = Depends(_guest),
                   runtime: RecapRuntime = Depends(_runtime)) -> dict:
        response.headers["Cache-Control"] = "no-store"
        try:
            result, revision = read_public_recap(runtime.store, game_id)
            if may_release_public_result is not None and not may_release_public_result(runtime.store, game_id, revision):
                raise StoreNotFound("This recap isn’t published.")
            return result
        except _StoreError as exc:
            raise _translate_store_error(exc) from exc

    @app.get("/api/v1/games/{game_id}/recap/settings")
    def read_settings(game_id: _GameId, response: Response, guest: dict = Depends(_guest),
                      runtime: RecapRuntime = Depends(_runtime)) -> dict:
        response.headers["Cache-Control"] = "no-store"
        try:
            return recap_settings(runtime.store, game_id, guest["guest_id"])
        except _StoreError as exc:
            raise _translate_store_error(exc) from exc

    @app.put("/api/v1/games/{game_id}/recap/publication", dependencies=[Depends(_csrf)])
    async def change_publication(game_id: _GameId, body: RecapPublication, request: Request, response: Response,
                                 guest: dict = Depends(_guest), runtime: RecapRuntime = Depends(_runtime)) -> dict:
        response.headers["Cache-Control"] = "no-store"
        guest_id = guest["guest_id"]
        try:
            runtime.store.require_game_owner(game_id, guest_id)
            settings = recap_settings(runtime.store, game_id, guest_id)
            if settings["revision"] != body.revision:
                raise StoreConflict("This match changed. Reload its recap settings.")
            snapshot = None
            if body.published:
                if may_release_public_result is not None and not may_release_public_result(runtime.store, game_id, body.revision):
                    raise StoreConflict("The spectator delay is still holding this result.")
                snapshot = await _public_story(runtime, game_id, guest_id, body.revision)
            if runtime.store.authenticate(_bearer(request) or "")["guest_id"] != guest_id:
                raise StoreForbidden("The recap session changed.")
            write_recap_publication(runtime.store, game_id, guest_id, body.revision, snapshot)
            return recap_settings(runtime.store, game_id, guest_id)
        except _StoreError as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError, OSError) as exc:
            raise HTTPException(409, "This match history cannot be verified.") from exc

    @app.put("/api/v1/games/{game_id}/recap/deck", dependencies=[Depends(_csrf)])
    def change_deck(game_id: _GameId, body: RecapDeckApproval, response: Response,
                    guest: dict = Depends(_guest), runtime: RecapRuntime = Depends(_runtime)) -> dict:
        response.headers["Cache-Control"] = "no-store"
        try:
            write_recap_deck(runtime.store, game_id, guest["guest_id"], body.revision, body.deck_id)
            return recap_settings(runtime.store, game_id, guest["guest_id"])
        except _StoreError as exc:
            raise _translate_store_error(exc) from exc
