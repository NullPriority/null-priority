"""Operator access to game performance summaries and sampled call stacks."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response

from .permissions import require_live_permissions
from .request_auth import HEX_ID_32_PATTERN, _bearer, _guest, _runtime, _translate_store_error
from .store import StoreNotFound


def register_game_performance_routes(app: FastAPI) -> None:
    def operator(request: Request, response: Response, guest=Depends(_guest), runtime=Depends(_runtime)):
        require_live_permissions(
            runtime.store, guest["guest_id"], _bearer(request) or "", "admin.manage_roles", "match.performance",
        )
        response.headers["Cache-Control"] = "private, no-store"
        if runtime.game_performance.sampler is None:
            raise HTTPException(503, "Game performance storage is unavailable.")
        return runtime.game_performance

    @app.get("/api/v1/admin/game-performance")
    def games(performance=Depends(operator)):
        return {"games": performance.games()}

    @app.get("/api/v1/admin/game-performance/{game_id}")
    def breakdown(
        game_id: Annotated[str, Path(pattern=HEX_ID_32_PATTERN)],
        before: Annotated[int | None, Query(gt=0, le=2**53 - 1)] = None,
        performance=Depends(operator),
    ):
        try:
            return performance.details(game_id, before)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
