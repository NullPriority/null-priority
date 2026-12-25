"""Private spectator request and host review routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Response

from .request_auth import HEX_ID_32_PATTERN, RequestRuntime, StrictModel, _csrf, _guest, _runtime
from .spectator_admission import (
    SpectatorAdmissionError,
    WatchDecision,
    decide_spectator_admission,
    host_spectator_requests,
    request_spectator_admission,
    viewer_spectator_requests,
)


_ID = Annotated[str, Path(pattern=HEX_ID_32_PATTERN)]


class _ProjectionNotifications(Protocol):
    def notify(self, game_id: str) -> None: ...


class _SpectatorRuntime(RequestRuntime, Protocol):
    @property
    def hub(self) -> _ProjectionNotifications: ...


class _Review(StrictModel):
    decision: WatchDecision


def register_spectator_admission_routes(app: FastAPI) -> None:
    router = APIRouter(prefix="/api/v1")
    write = [Depends(_csrf)]

    @router.get("/me/spectator-requests")
    def my_requests(
        response: Response, guest: dict = Depends(_guest), runtime: _SpectatorRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        return {"requests": viewer_spectator_requests(runtime.store, guest["guest_id"])}

    @router.post("/games/{game_id}/spectator-requests", dependencies=write)
    def request_watch(
        game_id: _ID, response: Response, guest: dict = Depends(_guest),
        runtime: _SpectatorRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            return {"status": request_spectator_admission(runtime.store, game_id, guest["guest_id"])}
        except SpectatorAdmissionError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.get("/games/{game_id}/spectator-requests")
    def incoming_requests(
        game_id: _ID, response: Response, guest: dict = Depends(_guest),
        runtime: _SpectatorRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            return {"requests": host_spectator_requests(runtime.store, game_id, guest["guest_id"])}
        except SpectatorAdmissionError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.put("/games/{game_id}/spectator-requests/{request_id}", dependencies=write)
    async def review_watch(
        game_id: _ID, request_id: _ID, body: _Review, response: Response, guest: dict = Depends(_guest),
        runtime: _SpectatorRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            status, revoked = await asyncio.to_thread(
                decide_spectator_admission, runtime.store, game_id, guest["guest_id"], request_id, body.decision,
            )
        except SpectatorAdmissionError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        if revoked:
            runtime.hub.notify(game_id)
        return {"status": status}

    app.include_router(router)
