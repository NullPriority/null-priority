"""Read-only, separately authorized spectator hand and deck endpoints."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Annotated, Any, Protocol

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request, Response

from quorune.carddb import CardRecord
from quorune.runtime import GameActor

from .game_deck_routes import GameDeckRuntime, submitted_deck_display
from .request_auth import HEX_ID_32_PATTERN, StrictModel, _bearer, _csrf, _guest, _runtime
from .spectator_admission import WatchDecision
from .spectator_delay import game_spectator_delay
from .spectator_share import (
    ShareScope, ShareSeat, SpectatorShareError, SpectatorShareGrant, current_spectator_share,
    decide_spectator_share, owner_spectator_shares, read_shared_submitted_deck,
    request_spectator_share, viewer_spectator_shares,
)
from .store import StoreForbidden


_ID = Annotated[str, Path(pattern=HEX_ID_32_PATTERN)]


class _ShareRuntime(GameDeckRuntime, Protocol):
    async def actor(self, game_id: str) -> GameActor: ...


class _ShareRequest(StrictModel):
    seat: ShareSeat
    scope: ShareScope


class _ShareReview(StrictModel):
    decision: WatchDecision


def _require_live_share(runtime: _ShareRuntime, game_id: str, guest_id: str) -> None:
    try:
        membership = runtime.store.game_membership(game_id, guest_id)
    except StoreForbidden:
        return
    policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
    if policy is not None and policy.holds(guest_id, membership):
        raise SpectatorShareError(403, "Live card sharing is unavailable in the delayed view.")


def _deck_display(runtime: _ShareRuntime, grant: SpectatorShareGrant, card_summary) -> dict[str, Any]:
    deck = read_shared_submitted_deck(runtime.store, grant)
    return {"scope": "deck", **submitted_deck_display(runtime, grant.game_id, deck, card_summary)}


async def _hand_display(runtime: _ShareRuntime, grant: SpectatorShareGrant) -> dict[str, Any]:
    actor = await runtime.actor(grant.game_id)
    cards = await actor.hand_display(grant.seat)
    if cards is None:
        raise SpectatorShareError(404, "This seat no longer has a live hand.")
    return {"scope": "hand", "cards": [
        {"name": card.name, "cid": card.cid, "quantity": card.quantity,
         "printing": card.printing.to_dict() if card.printing else None}
        for card in cards
    ]}


def register_spectator_share_routes(
    app: FastAPI, card_summary: Callable[[CardRecord], dict[str, Any]],
) -> None:
    router = APIRouter(prefix="/api/v1/games/{game_id}/spectator-shares")
    write = [Depends(_csrf)]

    @router.get("/viewer")
    def outgoing(
        game_id: _ID, response: Response, guest: dict = Depends(_guest), runtime: _ShareRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            _require_live_share(runtime, game_id, guest["guest_id"])
            return {"seats": viewer_spectator_shares(runtime.store, game_id, guest["guest_id"])}
        except SpectatorShareError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.post("", dependencies=write)
    def request_share(
        game_id: _ID, body: _ShareRequest, response: Response, guest: dict = Depends(_guest),
        runtime: _ShareRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            _require_live_share(runtime, game_id, guest["guest_id"])
            return request_spectator_share(runtime.store, game_id, guest["guest_id"], body.seat, body.scope)
        except SpectatorShareError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.get("/owner")
    def incoming(
        game_id: _ID, response: Response, guest: dict = Depends(_guest), runtime: _ShareRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            _require_live_share(runtime, game_id, guest["guest_id"])
            return {"requests": owner_spectator_shares(runtime.store, game_id, guest["guest_id"])}
        except SpectatorShareError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.put("/{request_id}", dependencies=write)
    def review(
        game_id: _ID, request_id: _ID, body: _ShareReview, response: Response, guest: dict = Depends(_guest),
        runtime: _ShareRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            _require_live_share(runtime, game_id, guest["guest_id"])
            return {"status": decide_spectator_share(runtime.store, game_id, guest["guest_id"], request_id, body.decision)}
        except SpectatorShareError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.get("/{request_id}/content")
    async def content(
        game_id: _ID, request_id: _ID, request: Request, response: Response, guest: dict = Depends(_guest),
        runtime: _ShareRuntime = Depends(_runtime),
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        guest_id = guest["guest_id"]
        try:
            _require_live_share(runtime, game_id, guest_id)
            grant = current_spectator_share(runtime.store, game_id, guest_id, request_id)
            if grant.scope == "hand":
                payload = await _hand_display(runtime, grant)
            else:
                payload = await asyncio.to_thread(_deck_display, runtime, grant, card_summary)
            if runtime.store.authenticate(_bearer(request) or "")["guest_id"] != guest_id:
                raise StoreForbidden("The spectator session changed during the read.")
            if current_spectator_share(runtime.store, game_id, guest_id, request_id) != grant:
                raise SpectatorShareError(403, "The card sharing permission changed during the read.")
            return payload
        except StoreForbidden as exc:
            raise HTTPException(403, "The spectator session is no longer authorized.") from exc
        except SpectatorShareError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    app.include_router(router)
