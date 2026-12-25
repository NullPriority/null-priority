from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Protocol
from urllib.parse import urlencode
import json

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from pydantic import model_validator
from starlette.concurrency import run_in_threadpool

from quorune.runtime import GameActor

from .deck_artwork import ArtworkDeck
from .deck_artwork_media import FULL_CARD_KIND, artwork_pixels
from .deck_artwork_publication import public_artwork_version, published_match_revision
from .deck_artwork_routes import _ID, _private, apply_artwork_presentation
from .match_artwork import MatchArtworkStore, match_artwork_decks, room_artwork_decks
from .match_artwork_tokens import catalog_token_art_key, match_token_artwork
from .deck_tokens import resolve_saved_deck_card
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


def _match_preload(runtime: MatchArtworkRuntime, store: MatchArtworkStore, game_id: str, owner: str):
    decks = match_artwork_decks(runtime.store, game_id)
    revisions = store.selected_revisions(game_id, decks)
    return _preload(runtime, store, owner, decks, revisions)


def _preload(runtime, store, owner, decks, revisions):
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
    for seat, deck in decks.items():
        if deck.owner != owner:
            continue
        try:
            definition = runtime.store.saved_deck(owner, deck.deck_id)
        except StoreNotFound:
            continue
        for entry in definition.entries:
            try:
                record = (resolve_saved_deck_card(catalog, entry) if entry.board == "tokens"
                          else catalog.lookup(entry.name, fuzzy=False))
            except KeyError:
                continue
            if record is None:
                continue
            for face in range(len(record.faces) or 1):
                if (seat, record.oracle_id, face) in alternate_faces:
                    continue
                query = {"size": "png", "face": str(face), "preview": "true", "preview_width": "976"}
                if face == 0 and record.layout in {"token", "double_faced_token"}:
                    # Generated tokens use a synthetic ID. Preloading the catalog
                    # UUID instead leaves a cold cache when the token arrives.
                    token_name = record.name if record.name.endswith(" Token") else record.name + " Token"
                    query.update(token_name=token_name, token_art=catalog_token_art_key(record))
                    originals.add(f"/api/v1/cards/token/image?{urlencode(query)}")
                    continue
                if entry.printing and entry.printing.set_code and entry.printing.collector_number:
                    query.update(edition=entry.printing.set_code, collector=entry.printing.collector_number)
                    if entry.printing.language:
                        query["language"] = entry.printing.language
                    query["fallback"] = "true"
                elif entry.printing and entry.printing.scryfall_id:
                    query.update(printing=entry.printing.scryfall_id, fallback="true")
                originals.add(f"/api/v1/cards/{record.oracle_id[:8]}/image?{urlencode(query)}")
    return _private({"version": saved_artwork_version(revisions), "faces": faces, "originals": sorted(originals)})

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


def register_match_artwork_routes(app: FastAPI, storage: Path) -> None:
    router = APIRouter(prefix="/api/v1/games/{game_id}/artwork")
    store = MatchArtworkStore(storage)
    app.state.match_artwork = store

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
        attached = match_artwork_decks(runtime.store, game).get(seat)
        return seat, attached or ArtworkDeck.from_deck(guest, deck_id, deck)

    def artwork_status(runtime: MatchArtworkRuntime, game: str, guest: str, membership: dict) -> dict:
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

    @app.get("/api/v1/rooms/{room_id}/artwork/preload")
    def lobby_preload(room_id: _ID, guest: dict = Depends(_guest),
                      runtime: MatchArtworkRuntime = Depends(_runtime)):
        owner = guest["guest_id"]
        try:
            seat = runtime.store.guest_seat(room_id, owner)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        # Keep every other seat's manifest, including bots, off this client.
        deck = room_artwork_decks(runtime.store, room_id).get(seat)
        decks = {seat: deck} if deck is not None and deck.owner == owner else {}
        return _preload(runtime, store, owner, decks, store.selected_revisions("", decks))

    @router.get("/preload")
    def preload(game_id: _ID, guest: dict = Depends(_guest), runtime: MatchArtworkRuntime = Depends(_runtime)):
        owner = guest["guest_id"]
        membership = member(runtime, game_id, owner)
        policy = game_spectator_delay(runtime.store, game_id) if membership["spectator"] else None
        if policy is not None and policy.holds(owner, membership):
            return _private({"version": None, "faces": [], "originals": []})
        return _match_preload(runtime, store, game_id, owner)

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
        known: Annotated[str | None, Query(pattern=SHA256_HEX_PATTERN)] = None,
        preview: bool = False,
        preview_width: Annotated[int, Query(ge=488, le=976)] = 976,
    ):
        return await _match_artwork_image(
            store, runtime, member, game_id, guest["guest_id"], reference, face, known, preview, preview_width,
        )

    app.include_router(router)
