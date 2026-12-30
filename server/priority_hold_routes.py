"""Authorized match-level priority holds and revision negotiation."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any, Literal, Protocol

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import Field

from quorune.priority_hold_sync import PriorityPolicyConflict, PriorityPolicyEdit
from quorune.runtime import GameActor, GameLifecycleConflict
from quorune.turn_priority_model import PRIORITY_STOP_IDS, PriorityWindowHolds

from .game_rewinds import GameRewinds
from .request_auth import HexId32, RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreForbidden, StoreNotFound
from .table_settings import MatchPrioritySettings, account_priority_defaults

if TYPE_CHECKING:
    from .native_game import NativeGames


class _PriorityRuntime(RequestRuntime, Protocol):
    native_games: NativeGames
    rewinds: GameRewinds
    priority_policies: MatchPrioritySettings

    async def actor(self, game_id: str) -> GameActor: ...


class PriorityPolicyRequest(StrictModel):
    version: int = Field(strict=True, ge=1, le=1)
    expected_revision: HexId32
    request_id: HexId32


class PriorityWindowRequest(StrictModel):
    steps: list[str] = Field(max_length=len(PRIORITY_STOP_IDS))
    seat_steps: dict[Literal["A", "B", "C", "D"], list[str]] = Field(default_factory=dict, max_length=4)
    preserve_empty: bool = Field(strict=True)
    resume_turn_after: int | None = Field(default=None, strict=True, ge=1, le=2**53 - 1)
    concede_on_return: bool = Field(default=False, strict=True)
    policy: PriorityPolicyRequest | None = None

    def holds(self) -> PriorityWindowHolds:
        return PriorityWindowHolds(
            tuple(self.steps), self.preserve_empty, self.resume_turn_after,
            concede_on_return=self.concede_on_return,
            seat_steps=tuple((active, tuple(steps)) for active, steps in self.seat_steps.items()),
        )


async def _priority_holds(
    game_id: str, request: Request, guest: dict[str, Any], runtime: _PriorityRuntime,
    body: PriorityWindowRequest | None = None,
) -> dict[str, Any]:
    guest_id, token = guest["guest_id"], _bearer(request) or ""
    edit = None
    if body is not None and body.policy is not None:
        edit = PriorityPolicyEdit(body.policy.expected_revision, body.policy.request_id)
    negotiated = body is None or edit is not None

    def check_timeline(expected: str | None) -> None:
        current = runtime.rewinds.public_state(game_id) or {}
        if current.get("status") == "applying" or current.get("timeline_id") != expected:
            raise PriorityPolicyConflict("The match timeline changed. Review the current priority settings.")

    try:
        _, seat = runtime.store.game_access(game_id, guest_id)
        native = game_id in runtime.native_games
        timeline = (runtime.rewinds.public_state(game_id) or {}).get("timeline_id") if negotiated or native else None

        def admit() -> None:
            if (runtime.store.authenticate(token)["guest_id"] != guest_id
                    or runtime.store.game_access(game_id, guest_id)[1] != seat):
                raise StoreForbidden("The game seat changed")
            if negotiated or native:
                check_timeline(timeline)
            if native and body is not None and runtime.rewinds.pending(game_id):
                raise PriorityPolicyConflict("Wait for the current rewind vote before changing priority settings.")

        if native:
            snapshot = await runtime.native_games.priority_holds(
                game_id, token, guest_id, seat,
                settings=body.model_dump(exclude_none=True) if body is not None else None,
                admit=admit,
            )
            if body is None:
                admit()
                defaults = account_priority_defaults(runtime.store.table_settings(guest_id)["preferences"])
                return {**snapshot, "defaults": defaults.to_dict()}
            return snapshot

        holds = body.holds() if body is not None else None

        def save(accepted: PriorityWindowHolds) -> None:
            current_timeline = timeline if negotiated else (runtime.rewinds.public_state(game_id) or {}).get("timeline_id")
            runtime.priority_policies.save(game_id, seat, guest_id, current_timeline, accepted, negotiated=negotiated)

        def restore() -> PriorityWindowHolds | None:
            return runtime.priority_policies.read(game_id, seat, guest_id, timeline)

        actor = await runtime.actor(game_id)
        receipt = await actor.configure_priority_window_holds(
            seat, holds, admit=admit, owner=guest_id, edit=edit,
            save=save if body is not None else None, restore=restore if negotiated else None,
        )
        if body is None and receipt is not None:
            admit()
            defaults = account_priority_defaults(runtime.store.table_settings(guest_id)["preferences"])
            return {**receipt.to_dict(), "defaults": defaults.to_dict()}
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except PriorityPolicyConflict as exc:
        raise HTTPException(409, {"code": "priority_policy_conflict", "message": str(exc)}) from exc
    except GameLifecycleConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except sqlite3.DatabaseError as exc:
        raise HTTPException(503, {"code": "priority_policy_unavailable", "message": "Priority settings are temporarily unavailable."}) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if receipt is not None:
        return receipt.to_dict()
    assert holds is not None
    return {"holds": holds.to_dict()}


def register_priority_hold_routes(app: FastAPI) -> None:
    @app.get("/api/v1/games/{game_id}/priority-holds")
    async def read_priority_holds(
        game_id: str, request: Request, guest: dict[str, Any] = Depends(_guest),
        runtime: _PriorityRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _priority_holds(game_id, request, guest, runtime)

    @app.put("/api/v1/games/{game_id}/priority-holds", dependencies=[Depends(_csrf)])
    async def update_priority_holds(
        game_id: str, body: PriorityWindowRequest, request: Request, guest: dict[str, Any] = Depends(_guest),
        runtime: _PriorityRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _priority_holds(game_id, request, guest, runtime, body)
