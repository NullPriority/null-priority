from __future__ import annotations

"""Authenticated public game browsing and participant profile history."""

import asyncio
from pathlib import Path
from typing import Any, Protocol

from fastapi import Depends, FastAPI, Response

from .request_auth import RequestRuntime, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreNotFound
from .profile_metrics import ProfileMetrics


class _ProfileRuntime(RequestRuntime, Protocol):
    profile_metrics: ProfileMetrics


def register_community_routes(app: FastAPI, record_root: Path) -> None:
    @app.get("/api/v1/me/profile")
    async def player_profile(
        response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: _ProfileRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        history, activity = await asyncio.gather(
            asyncio.to_thread(runtime.store.player_profile, guest["guest_id"], record_root),
            asyncio.to_thread(runtime.profile_metrics.activity, guest["guest_id"]),
        )
        return {"guest": guest, **history, "activity": activity}

    @app.get("/api/v1/public/games")
    async def browse_public_games(
        response: Response,
        _authenticated: dict[str, Any] = Depends(_guest),
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return {"games": runtime.store.public_games()}

    @app.get("/api/v1/public/games/{game_id}")
    async def view_public_game(
        game_id: str,
        response: Response,
        _authenticated: dict[str, Any] = Depends(_guest),
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return {"games": runtime.store.public_games(game_id)}

    @app.post("/api/v1/public/games/{game_id}/watch", dependencies=[Depends(_csrf)])
    async def watch_public_game(
        game_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room_id = runtime.store.watch_public_game(game_id, guest["guest_id"])
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        return {"game_id": game_id, "room_id": room_id}
