"""Game start, inspection, lifecycle control, and command submission routes."""

from __future__ import annotations

import asyncio
import re
import secrets
import time
from typing import TYPE_CHECKING, Any, Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import Field, field_validator

from quorune import CommandEnvelope, GameConfig
from quorune.card_programs.adapters import CardProgramSourceMismatch
from quorune.runtime import GameLifecycleConflict

from .game_stream_routes import scoped_game_packet
from .permissions import require_live_permission
from .request_auth import (
    StrictModel,
    _bearer,
    _csrf,
    _guest,
    _request_tab_id,
    _runtime,
    _translate_store_error,
)
from .room_deck_routes import occupied_lobby_request
from .room_rules import BROWSER_REVIEW_PROFILE
from .store import StoreConflict, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .app import ServerRuntime
else:
    ServerRuntime = Any


class RoomStartRequest(StrictModel):
    use_reviewed_card_data: bool = Field(default=False, strict=True)
    first_player: Literal["random", "A", "B", "C", "D"] = "random"
    starting_life: int | None = Field(default=None, strict=True, ge=1, le=2**53 - 1)
    backend: Literal["reference", "native"] = "reference"
    native_priority_controls: bool | None = Field(default=None, strict=True)


class StopGameRequest(StrictModel):
    reason: str = Field(
        default="Match stopped",
        min_length=1,
        max_length=500,
    )

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Stop reason cannot be blank")
        return normalized


class ResumeGameRequest(StrictModel):
    pass


async def _inspect_game_payload(
    runtime: ServerRuntime, game_id: str, guest_id: str, *, token: str | None = None,
) -> dict[str, Any]:
    try:
        return {"game": await runtime.game_summary(game_id, guest_id, token=token)}
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _register_room_start_route(
    app: FastAPI,
    *,
    auto_pass_empty_priority: bool,
    choose_first_player: Callable[[tuple[str, ...]], str],
) -> None:
    @app.post(
        "/api/v1/rooms/{room_id}/start",
        dependencies=[Depends(_csrf), Depends(occupied_lobby_request)],
    )
    async def start_game(
        room_id: str,
        request: Request,
        body: RoomStartRequest | None = None,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            options = body or RoomStartRequest()
            if options.native_priority_controls is not None and options.backend != "native":
                raise HTTPException(status_code=422, detail="Native priority controls require a native match")
            if options.backend == "native" and options.use_reviewed_card_data:
                raise StoreConflict("The native profile requires its pinned card program pack")
            start_spec = await asyncio.to_thread(
                runtime.store.start_spec, room_id, guest["guest_id"],
                use_reviewed_card_data=options.use_reviewed_card_data,
            )
            if start_spec.codex_seats and options.backend == "reference":
                require_live_permission(runtime.store, guest["guest_id"], _bearer(request) or "", "match.codex")
                runtime.codex_lobby.require_provider()
            profile = start_spec.profile
            if profile not in {"commander_duel", "commander_multiplayer"}:
                raise StoreConflict("Room has an unsupported format profile")
            first_player: str = options.first_player
            if first_player == "random":
                first_player = choose_first_player(tuple(start_spec.decks))
            elif first_player not in start_spec.decks:
                raise HTTPException(status_code=422, detail="Choose an occupied starting seat in this room")
            if options.backend == "native":
                return await runtime.native_games.start(
                    room_id, start_spec, first_player, options.starting_life, _bearer(request) or "",
                    priority_controls=options.native_priority_controls is True,
                )
            config = GameConfig(
                seed=start_spec.seed,
                profile=profile,
                review_profile=BROWSER_REVIEW_PROFILE,
                semantic_policy="trusted_only",
                auto_pass_empty_priority=auto_pass_empty_priority,
                realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
                manual_active_main_phase=True,
                # Retain every event for the browser's filtered public log.
                trace_level="debug",
            )
            if options.starting_life is not None:
                config.starting_life = options.starting_life
            session = await runtime.start_game(
                room_id, start_spec, config=config, first_player=first_player,
                use_reviewed_card_data=options.use_reviewed_card_data, token=_bearer(request) or "",
            )
        except CardProgramSourceMismatch as exc:
            raise HTTPException(status_code=409, detail={
                "code": "card_data_review_required",
                "message": "A submitted deck needs a card data review. Have each player check their deck before starting again.",
                "diagnostic_id": exc.diagnostic_id,
            }) from exc
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {
            "game_id": session.state.game_id,
            "room_id": room_id,
            "profile": profile,
            "state_revision": session.state.revision,
        }

def _register_game_read_routes(app: FastAPI) -> None:
    @app.get("/api/v1/games/{game_id}/state")
    async def game_state(
        game_id: str,
        request: Request,
        full: bool = False,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            guest_id = guest["guest_id"]
            return await scoped_game_packet(runtime, game_id, guest_id, _bearer(request) or "", full=full)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/v1/games/{game_id}")
    async def inspect_game(
        game_id: str,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _inspect_game_payload(
            runtime, game_id, guest["guest_id"], token=_bearer(request) or "",
        )

def _register_game_lifecycle_routes(app: FastAPI) -> None:
    @app.post(
        "/api/v1/games/{game_id}/stop",
        dependencies=[Depends(_guest), Depends(_csrf)],
    )
    async def stop_game(
        game_id: str,
        body: StopGameRequest,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id, token = guest["guest_id"], _bearer(request) or ""

        def admit(actor) -> None:
            runtime.game_control_access(game_id, guest_id, token, "match.pause", actor=actor)

        def admit_native(live: dict[str, Any]) -> None:
            runtime.game_control_access(game_id, guest_id, token, "match.pause", active_seats=live["active_seats"])
            runtime.rewinds.hold(game_id)

        try:
            moderator = runtime.game_control_access(game_id, guest_id, token, "match.pause")
            if game_id in runtime.native_games:
                result = await runtime.native_games.change_lifecycle(
                    game_id, "paused", body.reason, admit_native,
                )
                try:
                    return {"game": runtime.describe_game(game_id, guest_id, result)}
                except StoreForbidden:
                    if moderator:
                        return {"game": {"game_id": game_id, "status": result["status"]}}
                    raise
            result = await runtime.pause_game(game_id, body.reason, admit=admit)
            if moderator:
                try:
                    runtime.store.game_membership(game_id, guest["guest_id"])
                except StoreForbidden:
                    return {"game": {"game_id": game_id, "status": result["status"]}}
            return {"game": await runtime.game_summary(game_id, guest["guest_id"])}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except GameLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/v1/games/{game_id}/abandon", dependencies=[Depends(_csrf)])
    async def abandon_game(
        game_id: str, request: Request, guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id, token = guest["guest_id"], _bearer(request) or ""

        def admit() -> None:
            require_live_permission(runtime.store, guest_id, token, "match.abandon", game_id=game_id)

        try:
            admit()
            await runtime.abandon_game(game_id, "Match abandoned by a moderator", admit=admit)
            return {"game": {"game_id": game_id, "status": "aborted"}}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except GameLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post(
        "/api/v1/games/{game_id}/resume",
        dependencies=[Depends(_guest), Depends(_csrf)],
    )
    async def resume_game(
        game_id: str,
        body: ResumeGameRequest,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id, token = guest["guest_id"], _bearer(request) or ""

        def admit() -> bool:
            if runtime.rewinds.pending(game_id):
                raise GameLifecycleConflict("Finish the rewind vote before resuming")
            return runtime.game_control_access(game_id, guest_id, token, "match.resume")

        try:
            moderator = admit()
            if game_id in runtime.native_games:
                result = await runtime.native_games.change_lifecycle(game_id, "active", None, lambda _: admit())
                try:
                    return {"game": runtime.describe_game(game_id, guest_id, result)}
                except StoreForbidden:
                    if moderator:
                        return {"game": {"game_id": game_id, "status": result["status"]}}
                    raise
            actor = await runtime.resume_game(game_id, admit=admit)
            if moderator:
                try:
                    runtime.store.game_membership(game_id, guest["guest_id"])
                except StoreForbidden:
                    return {"game": {"game_id": game_id, "status": (await actor.inspect())["status"]}}
            return {"game": await runtime.game_summary(game_id, guest["guest_id"])}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except GameLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

def _register_game_command_route(app: FastAPI) -> None:
    @app.post(
        "/api/v1/games/{game_id}/commands",
        dependencies=[Depends(_guest), Depends(_csrf)],
        response_model=dict[str, Any],
    )
    async def submit_command(
        game_id: str,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any] | Response:
        try:
            _, seat = runtime.store.game_access(game_id, guest["guest_id"])
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        guest_id, token = guest["guest_id"], _bearer(request) or ""
        if runtime.projection_owner(game_id) is runtime.resident_commands:
            status, wire = await runtime.resident_commands.submit(game_id, token, guest_id, seat, await request.body())
            return Response(wire, status_code=status, media_type="application/json")
        principal = f"pilot:{seat}"
        try:
            raw = await request.json()
            if not isinstance(raw, dict):
                raise ValueError("Command envelope must be an object")
            envelope = CommandEnvelope.from_mapping(raw)
        except RecursionError as exc:
            raise HTTPException(status_code=422, detail="Command data is nested too deeply") from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        def admit() -> None:
            if runtime.store.authenticate(token)["guest_id"] != guest_id:
                raise StoreForbidden("The guest session is no longer available")
            if runtime.store.game_access(game_id, guest_id)[1] != seat:
                raise StoreForbidden("The game seat changed")

        try:
            if game_id in runtime.native_games:
                receipt = await runtime.native_games.submit(game_id, token, guest_id, seat, envelope)
                return {"receipt": receipt.to_dict()}
            actor = await runtime.actor(game_id)
            reported = re.fullmatch(r"([am]):([0-9]{1,7})(?::([0-9]{1,7}))?",
                                    request.headers.get("X-NP-Decision-Timing", ""))
            timing = (reported[1] == "a", int(reported[2]), int(reported[3]) if reported[3] else None) if reported else None
            intake_started = getattr(request.state, "command_intake_started_ns", None)
            receipt = await actor.command(principal, envelope, response_guest_id=guest_id, admit=admit,
                                          response_tab_id=_request_tab_id(request), browser_timing=timing,
                                          request_intake_ms=None if intake_started is None
                                          else (time.perf_counter_ns() - intake_started) // 1_000_000)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        return {"receipt": receipt.to_dict()}


def register_game_routes(
    app: FastAPI,
    *,
    auto_pass_empty_priority: bool,
    choose_first_player: Callable[[tuple[str, ...]], str] = secrets.choice,
) -> None:
    _register_room_start_route(
        app,
        auto_pass_empty_priority=auto_pass_empty_priority,
        choose_first_player=choose_first_player,
    )
    _register_game_read_routes(app)
    _register_game_lifecycle_routes(app)
    _register_game_command_route(app)
