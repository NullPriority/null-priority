from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Protocol
import json

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from pydantic import model_validator
from starlette.concurrency import run_in_threadpool

from quorune.runtime import GameActor

from .deck_artwork import ArtworkDeck
from .deck_artwork_media import FULL_CARD_KIND, artwork_pixels
from .deck_artwork_publication import public_artwork_version, published_match_revision
from .deck_artwork_routes import _ID, _private, apply_artwork_presentation
from .match_artwork import MatchArtworkStore, match_artwork_decks, room_artwork_decks
from .match_artwork_tokens import catalog_token_art_key, match_token_artwork
from .deck_image_preload import deck_images, original_images, submitted_lists
from . import sealed_print_delivery as sealed
from .request_auth import SHA256_HEX_PATTERN, RequestRuntime, StrictModel, _csrf, _guest, _runtime, _translate_store_error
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


def saved_artwork_version(revisions: dict[str, str]) -> str | None:
    return sha256(json.dumps(revisions, sort_keys=True).encode("ascii")).hexdigest() if revisions else None


def _match_preload(runtime: MatchArtworkRuntime, store: MatchArtworkStore, game_id: str, owner: str,
                   membership: dict, request: Request | None = None):
    decks = match_artwork_decks(runtime.store, game_id)
    revisions = store.selected_revisions(game_id, decks)
    submitted = submitted_lists(runtime.store, membership["room_id"], viewer=owner)
    packs = sealed.offers(runtime, membership["room_id"], owner, submitted, request) if (
        request and not membership["spectator"]) else {}
    return _preload(runtime, store, owner, decks, revisions, submitted, packs)


def _preload(runtime, store, owner, decks, revisions, submitted=None, packs=None):
    faces = store.preload_faces(decks, revisions, owner)
    alternate_faces = {(face["seat"], face["oracle"], face["face"]) for face in faces}
    originals = set()
    catalog = runtime.card_db
    for face in faces:
        face["preview_width"] = 976
        try:
            record = catalog.by_oracle_id(face["oracle"])
        except KeyError:
            continue
        if record.layout == "token":
            face["token_key"] = catalog_token_art_key(record)
    # The frozen list includes session-only imports, which never enter the
    # saved library. No other seat becomes visible through a public deck name.
    definitions = {seat: deck for seat, (_, deck) in (submitted or {}).items()}
    for seat, deck in decks.items():
        if deck.owner != owner or seat in definitions:
            continue
        try:
            definitions[seat] = runtime.store.saved_deck(owner, deck.deck_id)
        except StoreNotFound:
            continue
    for seat, definition in definitions.items():
        for card, printing in deck_images(catalog, definition):
            for image in original_images(card, printing):
                if (seat, image.oracle, image.face) not in alternate_faces:
                    originals.add(image.preview_url())
    return _private({"version": saved_artwork_version(revisions), "faces": faces, "originals": sorted(originals), **(packs or {})})

async def _match_artwork_image(store, runtime, member, game_id, owner, reference, face, known, preview, preview_width):
    membership = member(runtime, game_id, owner)
    policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
    if policy is not None and policy.holds(owner, membership):
        return _private({"png": None})
    seat = membership["seat"] if not membership["spectator"] else None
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
    deck = match_artwork_decks(runtime.store, game_id).get(subject.seat)
    if not subject.allows_shared_artwork and (deck is None or deck.owner != owner or seat != subject.seat):
        return _private({"png": None})

    def matching_image(visible_subject):
        image = store.public_image(
            game_id, visible_subject, known, own_deck=deck,
        )
        if image is None and visible_subject.allows_shared_artwork:
            shared = published_match_revision(
                runtime.store, cards, game_id, visible_subject.seat, visible_subject.oracle, visible_subject.face,
            )
            if shared:
                image = store.public_image(game_id, visible_subject, known, shared_revision=shared)
        return image

    if subject.token_key:
        match = match_token_artwork(runtime.store, store, cards, game_id, subject, deck, matching_image)
        if match is None:
            return _private({"png": None, "missing": True})
        record, image = match
    else:
        try:
            record = cards.by_oracle_id(subject.oracle)
        except KeyError:
            return _private({"png": None})
        image = matching_image(subject)
    try:
        card = record.presentation_face(subject.face)
    except IndexError:
        return _private({"png": None})
    if image is None and record.layout == "flip" and len(record.faces) == 2:
        # A verified complete flip print can serve its other visible orientation.
        alternate = replace(subject, face=1 - subject.face)
        image = matching_image(alternate)
        if image is None:
            return _private({"png": None, "missing": True})
        if (image.presentation is None or image.presentation.kind != FULL_CARD_KIND
                or not apply_artwork_presentation(subject.oracle, record.presentation_face(alternate.face), image.presentation)):
            return _private({"png": None})
        card["artwork_kind"] = FULL_CARD_KIND
    elif image is None:
        return _private({"png": None, "missing": True})
    elif image.presentation and not apply_artwork_presentation(record.oracle_id, card, image.presentation):
        return _private({"png": None})
    if image.png is None:
        return _private({"asset": image.cache_key, "png": None})
    if preview:
        pixels = await run_in_threadpool(artwork_pixels, image.png, True,
                                         width=488 if preview_width == 488 else 976)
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


def _artwork_member(runtime: MatchArtworkRuntime, game: str, guest: str) -> dict:
    try:
        return runtime.store.game_membership(game, guest)
    except StoreForbidden as exc:
        raise _translate_store_error(exc) from exc


def _artwork_submitted(runtime: MatchArtworkRuntime, game: str, guest: str) -> tuple[str, ArtworkDeck]:
    try:
        seat, deck_id, deck = runtime.store.game_submitted_deck(game, guest)
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    attached = match_artwork_decks(runtime.store, game).get(seat)
    return seat, attached or ArtworkDeck.from_deck(guest, deck_id, deck)


def _artwork_status(
    store: MatchArtworkStore, runtime: MatchArtworkRuntime, game: str, membership: dict,
) -> dict:
    result = store.status(game)
    decks = match_artwork_decks(runtime.store, game)
    revisions = store.selected_revisions(game, decks)
    if version := saved_artwork_version(revisions):
        result.update(active=True, saved_version=version, approved_seats=sorted(revisions))
    if version := public_artwork_version(runtime.store):
        result.update(active=True, public_version=version)
    if not membership["spectator"] and (revision := revisions.get(membership["seat"])):
        result.update(owner_revision=revision)
    return result


def register_match_artwork_routes(app: FastAPI, storage: Path) -> None:
    router = APIRouter(prefix="/api/v1/games/{game_id}/artwork")
    store = MatchArtworkStore(storage)
    app.state.match_artwork = store

    @router.get("/status")
    def status(game_id: _ID, guest: dict = Depends(_guest), runtime: MatchArtworkRuntime = Depends(_runtime)):
        membership = _artwork_member(runtime, game_id, guest["guest_id"])
        policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
        if policy is not None and policy.holds(guest["guest_id"], membership):
            return _private({"active": False})
        return _private(_artwork_status(store, runtime, game_id, membership))

    @router.get("/mine")
    def mine(game_id: _ID, guest: dict = Depends(_guest), runtime: MatchArtworkRuntime = Depends(_runtime)):
        owner = guest["guest_id"]
        seat, attached = _artwork_submitted(runtime, game_id, owner)
        choices = []
        for option in store.options(owner, attached.digest):
            try:
                runtime.store.saved_deck(owner, option["deck"])
            except StoreNotFound:
                continue
            choices.append(option)
        return _private({"choices": choices, "selected": store.current(game_id, seat),
                         **store.own_preference(game_id, seat, attached)})

    @app.get("/api/v1/rooms/{room_id}/artwork/preload")
    async def lobby_preload(room_id: _ID, request: Request, guest: dict = Depends(_guest),
                            runtime: MatchArtworkRuntime = Depends(_runtime),
                            bundle: Annotated[str | None, Query(pattern="^[0-9a-f]{32}$")] = None):
        owner = guest["guest_id"]
        if bundle:
            return await sealed.download(runtime, owner, request, bundle, room=room_id)
        return await run_in_threadpool(lobby_manifest, room_id, request, runtime, owner)

    def lobby_manifest(room_id, request, runtime, owner):
        try:
            room = runtime.store.room(room_id, owner)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        if room["spectator"] and room["game_id"]:
            membership = _artwork_member(runtime, room["game_id"], owner)
            policy = game_spectator_delay(runtime.store, room["game_id"])
            if policy is not None and policy.holds(owner, membership):
                return _private({"version": None, "faces": [], "originals": []})
        submitted = submitted_lists(runtime.store, room_id, viewer=owner)
        decks = {seat: deck for seat, deck in room_artwork_decks(runtime.store, room_id).items()
                 if seat in submitted and deck.owner == owner}
        packs = sealed.offers(runtime, room_id, owner, submitted, request) if not room["spectator"] else {}
        return _preload(runtime, store, owner, decks, store.selected_revisions("", decks), submitted, packs)

    @router.get("/preload")
    async def preload(game_id: _ID, request: Request, guest: dict = Depends(_guest),
                      runtime: MatchArtworkRuntime = Depends(_runtime),
                      bundle: Annotated[str | None, Query(pattern="^[0-9a-f]{32}$")] = None):
        owner = guest["guest_id"]
        if bundle:
            return await sealed.download(runtime, owner, request, bundle, game=game_id)
        return await run_in_threadpool(game_manifest, game_id, request, runtime, owner)

    def game_manifest(game_id, request, runtime, owner):
        membership = _artwork_member(runtime, game_id, owner)
        policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
        if policy is not None and policy.holds(owner, membership):
            return _private({"version": None, "faces": [], "originals": []})
        return _match_preload(runtime, store, game_id, owner, membership, request)

    @router.put("/selection", dependencies=[Depends(_csrf)])
    def select(game_id: _ID, choice: ArtworkChoice, guest: dict = Depends(_guest),
               runtime: MatchArtworkRuntime = Depends(_runtime)):
        owner = guest["guest_id"]
        seat, attached = _artwork_submitted(runtime, game_id, owner)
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
        return _private(_artwork_status(store, runtime, game_id, _artwork_member(runtime, game_id, owner)))

    @router.get("/image")
    async def image(
        game_id: _ID, reference: Annotated[str, Query(min_length=1, max_length=100)],
        face: Annotated[int, Query(ge=0, le=15)], guest: dict = Depends(_guest),
        runtime: MatchArtworkRuntime = Depends(_runtime),
        known: Annotated[str | None, Query(pattern=SHA256_HEX_PATTERN)] = None,
        preview: bool = False,
        preview_width: Annotated[int, Query(ge=488, le=976)] = 976,
    ):
        return await _match_artwork_image(
            store, runtime, _artwork_member, game_id, guest["guest_id"], reference, face, known, preview, preview_width,
        )

    app.include_router(router)
