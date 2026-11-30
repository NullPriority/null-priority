from __future__ import annotations

"""Authenticated public game browsing and participant profile history."""

import asyncio
from pathlib import Path
from typing import Any, Literal, Protocol

from fastapi import Depends, FastAPI, Response

from .community_games import describe_game_open_status
from .request_auth import RequestRuntime, _csrf, _guest, _runtime, _translate_store_error
from .spectator_delay import SpectatorDelay
from .store import StoreNotFound
from .profile_metrics import ProfileMetrics


class _ProfileRuntime(RequestRuntime, Protocol):
    profile_metrics: ProfileMetrics


class _DiscoveryRuntime(RequestRuntime, Protocol):
    spectator_delay: SpectatorDelay


def register_community_routes(app: FastAPI, record_root: Path) -> None:
    @app.get("/api/v1/me/profile")
    async def player_profile(
        response: Response,
        availability: Literal["summary", "verified"] = "verified",
        guest: dict[str, Any] = Depends(_guest),
        runtime: _ProfileRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        profile_options = {"refresh_outcomes": False} if availability == "summary" else {}
        history, activity = await asyncio.gather(
            asyncio.to_thread(runtime.store.player_profile, guest["guest_id"], record_root, **profile_options),
            asyncio.to_thread(runtime.profile_metrics.activity, guest["guest_id"]),
        )
        if availability == "verified":
            history["games"] = await asyncio.to_thread(describe_game_open_status, history["games"], record_root)
        return {"guest": guest, **history, "activity": activity}

    @app.get("/api/v1/public/games")
    async def browse_public_games(
        response: Response,
        availability: Literal["summary", "verified"] = "verified",
        guest: dict[str, Any] = Depends(_guest),
        runtime: _DiscoveryRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        rows = runtime.spectator_delay.discovery_rows(runtime.store.public_games(viewer_id=guest["guest_id"]))
        if availability == "verified":
            rows = await asyncio.to_thread(describe_game_open_status, rows, record_root)
        return {"games": rows}

    @app.get("/api/v1/public/games/{game_id}")
    async def view_public_game(
        game_id: str,
        response: Response,
        availability: Literal["summary", "verified"] = "verified",
        guest: dict[str, Any] = Depends(_guest),
        runtime: _DiscoveryRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        rows = runtime.spectator_delay.discovery_rows(runtime.store.public_games(game_id, viewer_id=guest["guest_id"]))
        if availability == "verified":
            rows = await asyncio.to_thread(describe_game_open_status, rows, record_root)
        return {"games": rows}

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
