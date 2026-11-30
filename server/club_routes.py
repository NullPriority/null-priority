"""Authenticated routes for private clubs and their game-night schedules."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from pydantic import StringConstraints, field_validator

from . import clubs
from .request_auth import RequestRuntime, StrictModel, _csrf, _guest, _runtime, _translate_store_error, same_http_origin
from .store import StoreConflict, StoreForbidden, StoreNotFound


_Id = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
_Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class _CreateClub(StrictModel):
    name: _Title


class _InviteCode(StrictModel):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


class _MemberRole(StrictModel):
    role: clubs.MemberRole


class _GameNight(StrictModel):
    title: _Title
    starts_at: Annotated[str, StringConstraints(max_length=64)]
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""

    @field_validator("starts_at")
    @classmethod
    def utc_start(cls, value: str) -> str:
        try:
            start = datetime.fromisoformat(value)
            if start.utcoffset() is not None:
                return start.astimezone(timezone.utc).isoformat()
        except (ValueError, OverflowError):
            pass
        raise ValueError("Use a date and time with a UTC offset.")


def _same_origin(request: Request) -> None:
    origins = request.headers.getlist("origin")
    base = request.base_url
    if len(origins) != 1 or not same_http_origin(origins[0], f"{base.scheme}://{base.netloc}"):
        raise HTTPException(403, "Club actions must use the current Null Priority site.")


def _call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except (StoreNotFound, StoreForbidden, StoreConflict) as exc:
        raise _translate_store_error(exc) from exc


def register_club_routes(app: FastAPI) -> None:
    router = APIRouter(prefix="/api/v1")
    write = [Depends(_same_origin), Depends(_csrf)]

    @router.get("/me/clubs")
    def my_clubs(guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return {"clubs": _call(clubs.list_clubs, runtime.store, guest["guest_id"])}

    @router.post("/clubs", status_code=201, dependencies=write)
    def create(body: _CreateClub, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return {"club_id": _call(clubs.create_club, runtime.store, guest["guest_id"], body.name)}

    @router.get("/clubs/{club_id}")
    def detail(club_id: _Id, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return {"club": _call(clubs.club_detail, runtime.store, club_id, guest["guest_id"])}

    @router.post("/clubs/{club_id}/invite", status_code=201, dependencies=write)
    def invite(club_id: _Id, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return _call(clubs.create_invite, runtime.store, club_id, guest["guest_id"])

    @router.delete("/clubs/{club_id}/invite", dependencies=write)
    def withdraw_invite(club_id: _Id, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        _call(clubs.revoke_invite, runtime.store, club_id, guest["guest_id"])
        return {"revoked": True}

    @router.post("/club-invites/preview", dependencies=write)
    def inspect_invite(body: _InviteCode, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return _call(clubs.preview_invite, runtime.store, guest["guest_id"], body.code)

    @router.post("/club-invites/accept", dependencies=write)
    def accept(body: _InviteCode, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return {"club_id": _call(clubs.accept_invite, runtime.store, guest["guest_id"], body.code)}

    @router.put("/clubs/{club_id}/members/{member_id}", dependencies=write)
    def member_role(club_id: _Id, member_id: _Id, body: _MemberRole,
                    guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        _call(clubs.change_member_role, runtime.store, club_id, guest["guest_id"], member_id, body.role)
        return {"role": body.role}

    @router.delete("/clubs/{club_id}/members/{member_id}", dependencies=write)
    def remove(club_id: _Id, member_id: _Id, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        _call(clubs.remove_member, runtime.store, club_id, guest["guest_id"], member_id)
        return {"removed": True}

    @router.delete("/clubs/{club_id}/membership", dependencies=write)
    def leave(club_id: _Id, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        _call(clubs.leave_club, runtime.store, club_id, guest["guest_id"])
        return {"left": True}

    @router.post("/clubs/{club_id}/nights", status_code=201, dependencies=write)
    def schedule(club_id: _Id, body: _GameNight, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        return {"night_id": _call(clubs.save_game_night, runtime.store, club_id, guest["guest_id"], **body.model_dump())}

    @router.put("/clubs/{club_id}/nights/{night_id}", dependencies=write)
    def reschedule(club_id: _Id, night_id: _Id, body: _GameNight,
                   guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        _call(clubs.save_game_night, runtime.store, club_id, guest["guest_id"], night_id=night_id, **body.model_dump())
        return {"night_id": night_id}

    @router.delete("/clubs/{club_id}/nights/{night_id}", dependencies=write)
    def cancel(club_id: _Id, night_id: _Id, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        _call(clubs.cancel_game_night, runtime.store, club_id, guest["guest_id"], night_id)
        return {"cancelled": True}

    app.include_router(router)
