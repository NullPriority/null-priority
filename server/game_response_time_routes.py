"""Self-service response timing history with authenticated seat scope."""

from typing import Annotated

from fastapi import Depends, FastAPI, Path, Query

from .game_response_times import response_time_breakdown, response_time_games
from .request_auth import HEX_ID_32_PATTERN, RequestRuntime, _guest, _runtime, _translate_store_error
from .store import StoreNotFound


def register_game_response_time_routes(app: FastAPI) -> None:
    @app.get("/api/v1/me/response-times")
    def recent(guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return {"games": response_time_games(runtime.store, guest["guest_id"])}

    @app.get("/api/v1/me/response-times/{game_id}")
    def breakdown(
        game_id: Annotated[str, Path(pattern=HEX_ID_32_PATTERN)],
        before_turn: Annotated[int | None, Query(ge=0, le=2**53 - 1)] = None,
        guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ):
        try:
            return response_time_breakdown(runtime.store, guest["guest_id"], game_id, before_turn=before_turn)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
