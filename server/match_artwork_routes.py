from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from pydantic import model_validator
from starlette.concurrency import run_in_threadpool

from quorune.runtime import GameActor

from .deck_artwork import ArtworkDeck
from .deck_artwork_media import FULL_CARD_KIND, artwork_pixels
from .deck_artwork_publication import public_artwork_version, published_match_revision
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
    use_default: bool = False

    @model_validator(mode="after")
    def complete_choice(self) -> ArtworkChoice:
        if self.use_default and (self.deck is not None or self.revision is not None):
            raise ValueError("Use the saved selection or a specific shared revision.")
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
            seat, deck_id, deck = runtime.store.game_submitted_deck(game, guest, prefer_saved_source=True)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        return seat, ArtworkDeck.from_deck(guest, deck_id, deck)

    def owner_deck(runtime: MatchArtworkRuntime, game: str, guest: str) -> ArtworkDeck | None:
        try:
            _, deck_id, deck = runtime.store.game_submitted_deck(game, guest, prefer_saved_source=True)
        except (StoreForbidden, StoreNotFound):
            return None
        return ArtworkDeck.from_deck(guest, deck_id, deck)

    def artwork_status(runtime: MatchArtworkRuntime, game: str, guest: str, membership: dict) -> dict:
        result = store.status(game)
        if version := public_artwork_version(runtime.store):
            result.update(active=True, public_version=version)
        if not membership["spectator"] and (deck := owner_deck(runtime, game, guest)):
            preference = store.own_preference(game, membership["seat"], deck)
            if not preference["original"] and (revision := preference["default_revision"]):
                result.update(active=True, owner_revision=revision)
        return result

    @router.get("/status")
    def status(game_id: _ID, guest: dict = Depends(_guest), runtime: MatchArtworkRuntime = Depends(_runtime)):
        membership = member(runtime, game_id, guest["guest_id"])
        policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
        if policy is not None and policy.holds(guest["guest_id"], membership):
            return _private({"active": False})
        return _private(artwork_status(runtime, game_id, guest["guest_id"], membership))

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
        return _private({"choices": choices, "selected": store.current(game_id, seat),
                         **store.own_preference(game_id, seat, attached)})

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
        store.select(game_id, seat, chosen, choice.revision, use_default=choice.use_default)
        return _private(artwork_status(runtime, game_id, owner, member(runtime, game_id, owner)))

    @router.get("/image")
    async def image(
        game_id: _ID, reference: Annotated[str, Query(min_length=1, max_length=100)],
        face: Annotated[int, Query(ge=0, le=15)], guest: dict = Depends(_guest),
        runtime: MatchArtworkRuntime = Depends(_runtime),
        known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
        preview: bool = False,
    ):
        owner = guest["guest_id"]
        membership = member(runtime, game_id, owner)
        policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
        if policy is not None and policy.holds(owner, membership):
            return _private({"png": None})
        seat = membership["seat"] if not membership["spectator"] else None
        own_deck = owner_deck(runtime, game_id, owner) if seat is not None else None
        try:
            actor = await runtime.actor(game_id)
            subject = await actor.artwork_subject(reference, face, seat)
        except (KeyError, ValueError) as exc:
            raise HTTPException(404, "The requested match is unavailable.") from exc
        if member(runtime, game_id, owner) != membership:
            raise HTTPException(403, "Game membership changed during the artwork request.")
        if subject is None:
            return _private({"png": None})
        cards = actor.service.session.card_db

        def matching_image(visible_subject):
            image = store.public_image(
                game_id, visible_subject, known, own_deck=own_deck if seat == subject.seat else None,
            )
            if image is None and visible_subject.public:
                shared = published_match_revision(
                    runtime.store, cards, game_id, visible_subject.seat, visible_subject.oracle, visible_subject.face,
                )
                if shared:
                    image = store.public_image(game_id, visible_subject, known, shared_revision=shared)
            return image

        try:
            record = cards.by_oracle_id(subject.oracle)
            card = record.presentation_face(subject.face)
        except (KeyError, IndexError):
            return _private({"png": None})
        image = matching_image(subject)
        if image is None and record.layout == "flip" and len(record.faces) == 2:
            # A verified complete flip print can serve its other visible orientation.
            alternate = replace(subject, face=1 - subject.face)
            image = matching_image(alternate)
            if (image is None or image.presentation is None or image.presentation.kind != FULL_CARD_KIND
                    or not apply_artwork_presentation(subject.oracle, record.presentation_face(alternate.face), image.presentation)):
                return _private({"png": None})
            card["artwork_kind"] = FULL_CARD_KIND
        elif image is None:
            return _private({"png": None})
        elif image.presentation and not apply_artwork_presentation(subject.oracle, card, image.presentation):
            return _private({"png": None})
        if image.png is None:
            return _private({"asset": image.cache_key, "png": None})
        if preview:
            pixels = await run_in_threadpool(artwork_pixels, image.png, True)
            try:
                current = await actor.artwork_subject(reference, face, seat)
            except (KeyError, ValueError) as exc:
                raise HTTPException(404, "The requested match is unavailable.") from exc
            if member(runtime, game_id, owner) != membership:
                raise HTTPException(403, "Game membership changed during the artwork request.")
            if current != subject or (policy is not None and policy.holds(owner, membership)):
                return _private({"png": None})
        else:
            pixels = artwork_pixels(image.png, False)
        result = {"asset": image.cache_key, **pixels, "card": card}
        if image.frame is not None:
            result["frame"] = image.frame.payload()
        if image.crop is not None:
            result["crop"] = image.crop.payload()
        return _private(result)

    app.include_router(router)
