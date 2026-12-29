"""Host assignment of a CPU pilot through the normal Commander deck admission path."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import Field

from quorune import DeckLoader, deck_list_fingerprint
from quorune.deck import MoxfieldFetchError
from quorune.deck_imports import DeckImportError

from .browser_deck_input import DeckRequest
from .browser_compression import public_catalog
from .codex_seat_config import DEFAULT_LOCAL_AI_DIFFICULTY, NAVIGATOR_DIFFICULTY, CodexSeatConfig
from .deck_readiness import has_integrity_blocker, programs_ready
from .duel_decks import practice_lists
from .request_auth import _bearer, _csrf, _guest, _runtime, _translate_store_error
from .room_deck_routes import (
    _apply_legality_confirmation,
    _resolve_deck_submission,
    _validate_upload,
    _warm_public_prints,
    occupied_lobby_request,
)
from .store import StoreConflict, StoreForbidden, StoreNotFound


class LocalAISeatRequest(DeckRequest):
    replace_own_seat: bool = Field(default=False, strict=True)
    difficulty: int = Field(default=DEFAULT_LOCAL_AI_DIFFICULTY, strict=True, ge=1, le=NAVIGATOR_DIFFICULTY)


def register_local_ai_routes(app: FastAPI) -> None:
    @app.get("/duel", include_in_schema=False)
    @app.get("/duel/", include_in_schema=False)
    async def duel_entry():
        return RedirectResponse("/tabletop#/duel", status_code=307)

    @app.get("/api/v1/local-ai/decks")
    async def duel_decks(request: Request, runtime=Depends(_runtime)):
        decks = await asyncio.to_thread(practice_lists)
        runtime.spawn(runtime.room_rules.warm_duel_starters(decks), name="prepare-duel-starters")
        return public_catalog({"decks": decks}, request.headers)

    @app.put(
        "/api/v1/rooms/{room_id}/local-ai-seats/{seat}",
        dependencies=[Depends(_csrf), Depends(occupied_lobby_request)],
    )
    async def assign_local_ai(
        room_id: str, seat: Literal["A", "B", "C", "D"], body: LocalAISeatRequest,
        request: Request, guest: dict[str, Any] = Depends(_guest), runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        owner = guest["guest_id"]
        store = runtime.store
        try:
            room = await asyncio.to_thread(store.room, room_id, owner)
            if room["owner_guest_id"] != owner:
                raise StoreForbidden("Only the room host can assign Local AI.")
            if room["status"] != "open":
                raise StoreConflict("Assign Local AI before starting the match.")
            target = next((row for row in room["seats"] if row["seat"] == seat), None)
            if target is None:
                raise StoreNotFound("Seat not found.")
            if body.replace_own_seat:
                if not target["mine"]:
                    raise StoreConflict("You can only hand your own seat to Local AI.")
            elif target["guest_id"] is not None or target.get("codex"):
                raise StoreConflict(f"Seat {seat} is already occupied.")

            loader = DeckLoader(runtime.card_db, cache_dir=runtime.settings.game_root.parent / "deck-cache")
            deck, shared = await _resolve_deck_submission(loader, runtime, owner, body)
            revision = runtime.room_rules.revision_for(owner, deck, body.saved_deck_id, shared)
            _warm_public_prints(runtime, room_id, deck)
            issues = await asyncio.to_thread(_validate_upload, loader, deck, runtime.room_rules.admission, revision)
            fingerprint = deck_list_fingerprint(deck)
            _apply_legality_confirmation(deck, body, issues, fingerprint)
            preflight, prepared = await runtime.room_rules.review_submission(
                deck, retained_snapshots=runtime.retained_card_databases,
                checked_revision=revision,
            )
            # The table can still choose the ordinary reviewed-snapshot flow.
            if not programs_ready(preflight) and not has_integrity_blocker(preflight):
                raise StoreConflict("This list needs additional rules support. Check it in the deck editor.")
            # Only a host who explicitly supplied this list can preload it.
            # Keep the submitter on this frozen submission, never on a shared review.
            preflight = {**preflight, "local_ai_submitter": owner}
            # This write rechecks host, credential, seat and submitted source atomically.
            deck_id = await asyncio.to_thread(
                store.assign_codex_seat, room_id, owner, seat, CodexSeatConfig.local_ai(body.difficulty),
                deck, fingerprint=fingerprint, preflight=preflight, replace_own_seat=body.replace_own_seat,
                source_deck_id=body.saved_deck_id, token=_bearer(request) or "", shared_source=shared,
            )
            runtime.room_rules.remember_deck(deck_id, prepared, room_id=room_id, revision=revision)
            runtime.warm_room_artwork(room_id)
            return {"room": await asyncio.to_thread(store.room, room_id, owner)}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError, MoxfieldFetchError, DeckImportError) as exc:
            raise HTTPException(422, str(exc).strip("'")[:600]) from None
