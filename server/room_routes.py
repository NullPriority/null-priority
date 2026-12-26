"""Room lifecycle and lobby membership HTTP routes."""

from __future__ import annotations

import asyncio
import secrets
from typing import TYPE_CHECKING, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import Field

from .lobby_lifecycle import APPROVAL_REQUIRED
from .request_auth import (
    HEX_ID_32_PATTERN,
    StrictModel,
    _csrf,
    _guest,
    _runtime,
    _translate_store_error,
)
from .store import RoomJoinNeedsApproval, StoreConflict, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .app import ServerRuntime
else:
    ServerRuntime = Any


class RoomRequest(StrictModel):
    seed: int | None = Field(default=None, ge=0, le=2**63 - 1)
    player_count: Literal[2, 4] = 4
    visibility: Literal["invite", "public"] = "public"


class TableMapRequest(StrictModel):
    table_map: Literal[
        "forge", "tide", "grove", "orrery", "glacier", "rose", "dune", "storm", "reef", "sakura",
        "clock", "library", "fen", "maple", "voyage", "jade", "crypt", "paper", "hive", "eclipse",
        "lido", "transit", "quiet",
    ] | None


class JoinRoomRequest(StrictModel):
    invite_code: str = Field(min_length=20, max_length=64)
    seat: str = Field(pattern=r"^[A-Da-d]$")


class WatchRoomRequest(StrictModel):
    invite_code: str = Field(min_length=20, max_length=64)


def register_room_routes(app: FastAPI) -> None:
    @app.post("/api/v1/rooms", status_code=201, dependencies=[Depends(_csrf)])
    async def create_room(
        body: RoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        seed = body.seed if body.seed is not None else secrets.randbits(63)
        try:
            room, invite = runtime.store.create_room(
                guest["guest_id"],
                seed=seed,
                player_count=body.player_count,
                visibility=body.visibility,
            )
        except StoreConflict as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room, "invite_code": invite}

    @app.post("/api/v1/rooms/join", dependencies=[Depends(_csrf)])
    async def join_room(
        body: JoinRoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.join_room(
                guest["guest_id"],
                invite_code=body.invite_code,
                seat=body.seat,
            )
        except RoomJoinNeedsApproval as exc:
            raise HTTPException(409, APPROVAL_REQUIRED) from exc
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room}

    @app.post("/api/v1/rooms/watch", dependencies=[Depends(_csrf)])
    async def watch_room(
        body: WatchRoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.join_spectator(
                guest["guest_id"],
                invite_code=body.invite_code,
            )
            room = runtime.spectator_room_status(room, guest["guest_id"])
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room}

    @app.get("/api/v1/rooms/{room_id}")
    async def get_room(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room = await asyncio.to_thread(runtime.store.room, room_id, guest["guest_id"])
            runtime.room_rules.schedule(room)
            return {"room": runtime.spectator_room_status(room, guest["guest_id"])}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc

    @app.post(
        "/api/v1/rooms/{room_id}/invite",
        dependencies=[Depends(_csrf)],
    )
    async def rotate_room_invite(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, str]:
        try:
            invite_code = runtime.store.rotate_invite(
                room_id,
                guest["guest_id"],
            )
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"invite_code": invite_code}

    @app.put("/api/v1/rooms/{room_id}/table-map", dependencies=[Depends(_csrf)])
    async def set_table_map(
        room_id: str,
        body: TableMapRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            await asyncio.to_thread(runtime.store.set_table_map, room_id, guest["guest_id"], body.table_map)
        except (StoreForbidden, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"table_map": body.table_map}

    @app.post(
        "/api/v1/rooms/{room_id}/replace",
        dependencies=[Depends(_csrf)],
    )
    async def replace_room(
        room_id: str,
        body: RoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        seed = body.seed if body.seed is not None else secrets.randbits(63)
        try:
            room, invite_code = runtime.store.replace_room(
                room_id,
                guest["guest_id"],
                seed=seed,
                player_count=body.player_count,
            )
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room, "invite_code": invite_code}

    @app.delete(
        "/api/v1/rooms/{room_id}/seats/{seat}",
        dependencies=[Depends(_csrf)],
    )
    async def remove_room_seat(
        room_id: str,
        seat: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
        expected_token: str | None = Query(default=None, pattern=HEX_ID_32_PATTERN),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.remove_seat(room_id, guest["guest_id"], seat, expected_token=expected_token)
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room}

    @app.delete(
        "/api/v1/rooms/{room_id}/membership",
        dependencies=[Depends(_csrf)],
    )
    async def leave_room(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, bool]:
        try:
            runtime.store.leave_room(room_id, guest["guest_id"])
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"left": True}
