"""Private, read-only game boundary capture and owner-scoped bookmark history."""

from __future__ import annotations

import asyncio
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, HTTPException, Path, Request, Response
from pydantic import Field, StringConstraints

from quorune.decision_bookmark_boundary import DecisionBookmarkConflict, DecisionBookmarkDenied, DecisionBookmarkRequest
from quorune.runtime import GameActor

from .decision_bookmarks import current_bookmark_seat, recent_decision_bookmarks, save_decision_bookmark
from .request_auth import HEX_ID_32_PATTERN, RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime
from .store import StoreForbidden, token_hash


class _BookmarkRuntime(RequestRuntime, Protocol):
    async def actor(self, game_id: str) -> GameActor: ...


class _BookmarkBody(StrictModel):
    decision_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    expected_view_revision: int = Field(ge=0, strict=True)
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")]


def register_decision_bookmark_routes(app: FastAPI) -> None:
    @app.post("/api/v1/games/{game_id}/decision-bookmarks", dependencies=[Depends(_csrf)])
    async def bookmark_decision(
        game_id: Annotated[str, Path(pattern=HEX_ID_32_PATTERN)],
        body: _BookmarkBody, request: Request, response: Response,
        guest: dict = Depends(_guest), runtime: _BookmarkRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        guest_id = guest["guest_id"]
        try:
            seat = current_bookmark_seat(runtime.store, game_id, guest_id)
            actor = await runtime.actor(game_id)
            boundary = await actor.decision_bookmark(DecisionBookmarkRequest(
                seat.seat, body.decision_id, body.expected_view_revision,
            ))
            saved = await asyncio.to_thread(
                save_decision_bookmark, runtime.store, guest_id, token_hash(_bearer(request) or ""),
                seat, boundary, body.label,
            )
        except StoreForbidden as exc:
            raise HTTPException(403, "The bookmarking session is no longer authorized.") from exc
        except DecisionBookmarkDenied as exc:
            raise HTTPException(403, str(exc)) from exc
        except DecisionBookmarkConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"bookmark": saved}

    @app.get("/api/v1/me/decision-bookmarks")
    def my_decision_bookmarks(
        response: Response, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        return {"bookmarks": recent_decision_bookmarks(runtime.store, guest["guest_id"])}
