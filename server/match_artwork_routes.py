from __future__ import annotations

import base64
from pathlib import Path
from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from pydantic import model_validator

from quorune.runtime import GameActor

from .deck_artwork import ArtworkDeck
from .deck_artwork_routes import _ID, _private, apply_artwork_presentation
from .match_artwork import MatchArtworkStore
from .request_auth import RequestRuntime, StrictModel, _csrf, _guest, _runtime, _translate_store_error
from .spectator_delay import game_spectator_delay
from .store import StoreConflict, StoreForbidden, StoreNotFound


class MatchArtworkRuntime(RequestRuntime, Protocol):
    async def actor(self, game_id: str) -> GameActor: ...


class ArtworkChoice(StrictModel):
    deck: _ID | None = None
    revision: _ID | None = None

    @model_validator(mode="after")
    def complete_choice(self) -> ArtworkChoice:
        if (self.deck is None) != (self.revision is None):
            raise ValueError("Select the saved deck and immutable artwork revision together.")
        return self


def register_match_artwork_routes(app: FastAPI, storage: Path) -> None:
    router = APIRouter(prefix="/api/v1/games/{game_id}/artwork")
    store = MatchArtworkStore(storage)

    def member(runtime: MatchArtworkRuntime, game: str, guest: str) -> dict:
        try:
            return runtime.store.game_membership(game, guest)
        except StoreForbidden as exc:
            raise _translate_store_error(exc) from exc

    def submitted(runtime: MatchArtworkRuntime, game: str, guest: str) -> tuple[str, ArtworkDeck]:
        try:
            seat, deck_id, deck = runtime.store.game_submitted_deck(game, guest)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        return seat, ArtworkDeck.from_deck(guest, deck_id, deck)

    @router.get("/status")
    def status(game_id: _ID, guest: dict = Depends(_guest), runtime: MatchArtworkRuntime = Depends(_runtime)):
        membership = member(runtime, game_id, guest["guest_id"])
        policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
        if policy is not None and policy.holds(guest["guest_id"], membership):
            return _private({"active": False})
        return _private(store.status(game_id))

    @router.get("/mine")
    def mine(game_id: _ID, guest: dict = Depends(_guest), runtime: MatchArtworkRuntime = Depends(_runtime)):
        owner = guest["guest_id"]
        seat, attached = submitted(runtime, game_id, owner)
        choices = []
        for option in store.options(owner, attached.digest):
            try:
                runtime.store.saved_deck(owner, option["deck"])
            except StoreNotFound:
                continue
            choices.append(option)
        return _private({"choices": choices, "selected": store.current(game_id, seat)})

    @router.put("/selection", dependencies=[Depends(_csrf)])
    def select(game_id: _ID, choice: ArtworkChoice, guest: dict = Depends(_guest),
               runtime: MatchArtworkRuntime = Depends(_runtime)):
        owner = guest["guest_id"]
        seat, attached = submitted(runtime, game_id, owner)
        chosen = attached
        if choice.deck is not None:
            try:
                definition = runtime.store.saved_deck(owner, choice.deck)
                chosen = ArtworkDeck.from_deck(owner, choice.deck, definition)
                if attached.digest != chosen.digest:
                    raise StoreConflict("That artwork belongs to a different deck revision.")
            except (StoreConflict, StoreNotFound) as exc:
                raise _translate_store_error(exc) from exc
        store.select(game_id, seat, chosen, choice.revision)
        return _private(store.status(game_id))

    @router.get("/image")
    async def image(
        game_id: _ID, reference: Annotated[str, Query(min_length=1, max_length=100)],
        face: Annotated[int, Query(ge=0, le=15)], guest: dict = Depends(_guest),
        runtime: MatchArtworkRuntime = Depends(_runtime),
        known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
    ):
        owner = guest["guest_id"]
        membership = member(runtime, game_id, owner)
        policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
        if policy is not None and policy.holds(owner, membership):
            return _private({"png": None})
        if not store.status(game_id)["active"]:
            return _private({"png": None})
        try:
            actor = await runtime.actor(game_id)
            subject = await actor.artwork_subject(reference, face)
        except (KeyError, ValueError) as exc:
            raise HTTPException(404, "The requested match is unavailable.") from exc
        if member(runtime, game_id, owner) != membership:
            raise HTTPException(403, "Game membership changed during the artwork request.")
        image = store.public_image(game_id, subject, known) if subject is not None else None
        if image is None or subject is None:
            return _private({"png": None})
        if image.png is None and image.presentation is None:
            return _private({"asset": image.cache_key, "png": None})
        try:
            card = actor.service.session.card_db.by_oracle_id(subject.oracle).presentation_face(subject.face)
        except (KeyError, IndexError):
            return _private({"png": None})
        if image.presentation and not apply_artwork_presentation(subject.oracle, card, image.presentation):
            return _private({"png": None})
        if image.png is None:
            return _private({"asset": image.cache_key, "png": None})
        result = {"asset": image.cache_key, "png": base64.b64encode(image.png).decode("ascii"), "card": card}
        if image.frame is not None:
            result["frame"] = image.frame.payload()
        if image.crop is not None:
            result["crop"] = image.crop.payload()
        return _private(result)

    app.include_router(router)
