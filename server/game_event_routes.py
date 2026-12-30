"""Authorized public event log pages and their delayed spectator view."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Protocol

from fastapi import Depends, FastAPI, HTTPException, Query, Request

from .request_auth import RequestRuntime, _bearer, _guest, _runtime, _translate_store_error
from .spectator_delay import SpectatorDelay
from .store import StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .native_game import NativeGames


class _EventActor(Protocol):
    async def public_events(self, *, after: int = 0, limit: int = 100, newest: bool = False,
                            before: int | None = None) -> dict[str, Any]: ...


class _EventRuntime(RequestRuntime, Protocol):
    spectator_delay: SpectatorDelay
    native_games: NativeGames

    async def actor(self, game_id: str) -> _EventActor: ...

    def delayed_delivery(self, game_id: str, guest_id: str, member: Mapping[str, Any]) -> bool: ...

    def warm_delayed_game(self, game_id: str) -> None: ...


async def _read_page(runtime: _EventRuntime, request: Request, game_id: str, guest_id: str,
                     *, after: int = 0, limit: int, newest: bool = False, before: int | None = None) -> dict[str, Any]:
    try:
        token = _bearer(request) or ""
        member = runtime.store.game_membership(game_id, guest_id)
        delayed = runtime.delayed_delivery(game_id, guest_id, member)
        if delayed:
            runtime.warm_delayed_game(game_id)
            page = runtime.spectator_delay.event_page(game_id, after=after, limit=limit, newest=newest, before=before)
        elif game_id in runtime.native_games:
            page = await runtime.native_games.public_events(
                game_id, token, guest_id, member["seat"], after=after, limit=limit, newest=newest, before=before,
            )
        else:
            actor = await runtime.actor(game_id)
            if newest:
                page = await actor.public_events(limit=limit, newest=True, before=before)
            else:
                page = await actor.public_events(after=after, limit=limit)
        if runtime.store.authenticate(token)["guest_id"] != guest_id:
            raise StoreForbidden("Game access changed while opening the log")
        current = runtime.store.game_membership(game_id, guest_id)
        if (current["spectator"], current["seat"]) != (member["spectator"], member["seat"]):
            raise StoreForbidden("Game access changed while opening the log")
        if not delayed and runtime.delayed_delivery(game_id, guest_id, current):
            runtime.warm_delayed_game(game_id)
            return runtime.spectator_delay.event_page(
                game_id, after=after, limit=limit, newest=newest, before=before,
            )
        return page
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc


def register_game_event_routes(app: FastAPI) -> None:
    @app.get("/api/v1/games/{game_id}/events/history")
    async def public_game_event_history(
        game_id: str, request: Request, before: int | None = Query(default=None, ge=1),
        limit: int = Query(default=100, ge=1, le=200),
        guest: dict[str, Any] = Depends(_guest), runtime: _EventRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _read_page(runtime, request, game_id, guest["guest_id"], limit=limit, newest=True, before=before)

    @app.get("/api/v1/games/{game_id}/events")
    async def public_game_events(
        game_id: str, request: Request, after: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
        guest: dict[str, Any] = Depends(_guest), runtime: _EventRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _read_page(runtime, request, game_id, guest["guest_id"], limit=limit, after=after)
