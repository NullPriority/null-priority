"""Host configuration for delayed public spectator views."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Response
from pydantic import Field

from .request_auth import HEX_ID_32_PATTERN, RequestRuntime, StrictModel, _csrf, _guest, _runtime
from .room_presence import _same_origin
from .spectator_delay import MAX_DELAY_SECONDS, SpectatorDelayError, configure_spectator_delay


class SpectatorDelaySettings(StrictModel):
    delay_seconds: int | None = Field(strict=True, ge=1, le=MAX_DELAY_SECONDS)


def register_spectator_delay_routes(app: FastAPI) -> None:
    @app.put("/api/v1/rooms/{room_id}/spectator-delay", dependencies=[Depends(_same_origin), Depends(_csrf)])
    async def update_spectator_delay(
        room_id: Annotated[str, Path(pattern=HEX_ID_32_PATTERN)], settings: SpectatorDelaySettings, response: Response,
        guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            await asyncio.to_thread(configure_spectator_delay, runtime.store, room_id, guest["guest_id"], settings.delay_seconds)
        except SpectatorDelayError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        return {"spectator_delay_seconds": settings.delay_seconds}
