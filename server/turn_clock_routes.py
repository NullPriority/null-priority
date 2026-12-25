"""Owner-only controls for the informational turn clock."""

from __future__ import annotations

from typing import Annotated, Any, Protocol

from fastapi import Depends, FastAPI, HTTPException, Path, Request, Response
from pydantic import Field, model_validator

from .request_auth import HEX_ID_32_PATTERN, RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreForbidden, StoreNotFound
from .turn_clock import TurnClockConflict, TurnClockOperation, TurnClockRegistry


class _ClockHub(Protocol):
    def notify(self, game_id: str) -> None: ...


class _ClockRuntime(RequestRuntime, Protocol):
    turn_clocks: TurnClockRegistry
    hub: _ClockHub

    async def game_summary(self, game_id: str, guest_id: str) -> dict[str, Any]: ...


class TurnClockChange(StrictModel):
    operation: TurnClockOperation
    expected_turn_sequence: int = Field(ge=0, strict=True)
    duration_seconds: int | None = Field(default=None, ge=1, le=3600, strict=True)

    @model_validator(mode="after")
    def duration_for_configuration(self) -> TurnClockChange:
        if (self.operation == "configure") != (self.duration_seconds is not None):
            raise ValueError("Supply duration_seconds when configuring the clock.")
        return self


def register_turn_clock_routes(app: FastAPI) -> None:
    @app.post("/api/v1/games/{game_id}/turn-clock", dependencies=[Depends(_csrf)])
    async def change_turn_clock(
        game_id: Annotated[str, Path(pattern=HEX_ID_32_PATTERN)],
        body: TurnClockChange, request: Request, response: Response, guest: dict = Depends(_guest),
        runtime: _ClockRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        guest_id = guest["guest_id"]
        try:
            runtime.store.require_game_owner(game_id, guest_id)
            lifecycle = await runtime.game_summary(game_id, guest_id)
            if runtime.store.authenticate(_bearer(request) or "")["guest_id"] != guest_id:
                raise StoreForbidden("The turn clock session changed.")
            runtime.store.require_game_owner(game_id, guest_id)
            if lifecycle["turn_sequence"] != body.expected_turn_sequence:
                raise TurnClockConflict("The turn changed. Try again from the current table.")
            clock = runtime.turn_clocks.change(
                game_id, body.expected_turn_sequence, lifecycle["status"], body.operation, body.duration_seconds,
            )
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except TurnClockConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        runtime.hub.notify(game_id)
        return {"turn_clock": clock}
