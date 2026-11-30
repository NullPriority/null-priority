"""Authenticated club standings, reporting, and confirmation routes."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Path as PathParameter
from pydantic import StringConstraints

from . import club_standings as standings
from .club_routes import _call, _same_origin
from .request_auth import RequestRuntime, StrictModel, _csrf, _guest, _runtime


_Id = Annotated[str, PathParameter(pattern=r"^[0-9a-f]{32}$")]


class _ReportMatch(StrictModel):
    game_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


def register_club_standings_routes(app: FastAPI, record_root: Path) -> None:
    router = APIRouter(prefix="/api/v1/clubs/{club_id}")
    write = [Depends(_same_origin), Depends(_csrf)]

    @router.get("/standings")
    def read(club_id: _Id, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return _call(standings.club_standings, runtime.store, club_id, guest["guest_id"])

    @router.post("/matches", dependencies=write)
    def report(club_id: _Id, body: _ReportMatch, guest: dict = Depends(_guest),
               runtime: RequestRuntime = Depends(_runtime)):
        report_id = _call(
            standings.report_match, runtime.store, record_root, club_id, guest["guest_id"], body.game_id,
        )
        return {"report_id": report_id}

    @router.post("/matches/{report_id}/confirm", dependencies=write)
    def confirm(club_id: _Id, report_id: _Id, guest: dict = Depends(_guest),
                runtime: RequestRuntime = Depends(_runtime)):
        _call(standings.confirm_match, runtime.store, record_root, club_id, guest["guest_id"], report_id)
        return {"confirmed": True}

    app.include_router(router)
