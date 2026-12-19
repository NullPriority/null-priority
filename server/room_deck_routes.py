from __future__ import annotations

"""Room deck submission and format confirmation."""

import asyncio
import hashlib
import json
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response

from quorune import DeckDefinition, DeckLoader, deck_list_fingerprint
from quorune.deck import MoxfieldFetchError
from quorune.deck_imports import DeckImportError

from .browser_deck_input import DeckRequest, _browser_deck_input
from .data import CardImageCache
from .deck_import_match import matching_imports
from .deck_library_routes import deck_editor_payload
from .deck_readiness import compact_deck_preflight, has_integrity_blocker
from .lobby_lifecycle import LEASE_RENEWAL, lobby_time, refresh_lobby_lease
from .request_auth import _csrf, _guest, _runtime, _translate_store_error
from .store import StoreConflict, StoreForbidden, StoreNotFound


def _legality_confirmation_fingerprint(
    deck_fingerprint: str,
    issues: list[dict[str, Any]],
) -> str:
    payload = json.dumps(
        {
            "schema_version": 1,
            "deck_list_fingerprint": deck_fingerprint,
            "issues": issues,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_upload(loader: DeckLoader, deck: DeckDefinition) -> list[dict[str, Any]]:
    issues = loader.validate_commander_deck(deck, check_legality=False)
    legality_issues = loader.commander_legality_issues(deck)
    issues.extend(issue["message"] for issue in legality_issues if not issue["confirmable"])
    if issues:
        raise StoreConflict("; ".join(issues))
    return legality_issues


def _renew_occupied_lobby(store, room_id: str, guest_id: str) -> None:
    # Preserve the ordinary poll policy, including expiry, human membership
    # and observer restrictions. Never hold a write transaction during setup.
    with store._connection(write=True) as db:
        refresh_lobby_lease(db, room_id, guest_id, lobby_time())


async def occupied_lobby_request(room_id: str, guest=Depends(_guest), runtime=Depends(_runtime)):
    """A human waiting on validation or a game start may have no lobby poll."""
    async def renew():
        await asyncio.to_thread(_renew_occupied_lobby, runtime.store, room_id, guest["guest_id"])

    async def heartbeat():
        while True:
            await asyncio.sleep(LEASE_RENEWAL.total_seconds() / 2)
            await renew()

    await renew()
    pending = asyncio.create_task(heartbeat())
    try:
        yield
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


def register_room_deck_routes(app: FastAPI) -> None:
    def editor(runtime, submitted: tuple[str, DeckDefinition]) -> dict[str, Any]:
        source_id, definition = submitted
        return {"source_deck_id": source_id, **deck_editor_payload(runtime.card_db, definition)}

    @app.get("/api/v1/rooms/{room_id}/deck")
    def submitted_deck(
        room_id: str,
        response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        submitted = runtime.store.room_deck_editor(guest["guest_id"], room_id)
        if submitted is None:
            raise HTTPException(status_code=404, detail="Editable room deck not found")
        response.headers["Cache-Control"] = "private, no-store"
        return editor(runtime, submitted)

    @app.put(
        "/api/v1/rooms/{room_id}/deck",
        dependencies=[Depends(_csrf), Depends(occupied_lobby_request)],
    )
    async def upload_deck(
        room_id: str,
        body: DeckRequest,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            loader = DeckLoader(
                runtime.card_db,
                cache_dir=runtime.settings.game_root.parent / "deck-cache",
            )
            followed_source = None
            precon_deck = None
            if body.precon_id:
                precon_deck = await asyncio.to_thread(runtime.precons.deck_for_play, body.precon_id)
            elif library_id := body.followed_deck_id or body.liked_deck_id:
                followed_source = await asyncio.to_thread(
                    runtime.store.followed_deck_for_play, guest["guest_id"], library_id, liked=bool(body.liked_deck_id),
                )
            review = body.review_import and not body.legality_confirmation
            matches = []
            if review and body.source_url:
                matches = await asyncio.to_thread(matching_imports, runtime.store, guest["guest_id"],
                                                  source=body.source_url.strip())
            deck = await asyncio.to_thread(
                _browser_deck_input, loader, runtime.store, guest["guest_id"], body,
                followed_deck=followed_source.deck if followed_source is not None else None,
                precon_deck=precon_deck, refresh=bool(matches),
            )
            if review and body.decklist.strip():
                matches = await asyncio.to_thread(matching_imports, runtime.store, guest["guest_id"], deck=deck)
            if matches:
                raise HTTPException(409, detail={
                    "code": "existing_deck_import", "message": "This deck is already in your library.",
                    "deck": deck.to_dict(), "matches": matches,
                })
            legality_issues = await asyncio.to_thread(_validate_upload, loader, deck)
            deck_fingerprint = deck_list_fingerprint(deck)
            legality_confirmation = None
            if legality_issues:
                legality_confirmation = _legality_confirmation_fingerprint(
                    deck_fingerprint,
                    legality_issues,
                )
                if body.legality_confirmation != legality_confirmation:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "legality_confirmation_required",
                            "message": (
                                "This list contains preview cards that are present "
                                "in Scryfall but are not yet Commander-legal."
                            ),
                            "confirmation": legality_confirmation,
                            "deck_list_fingerprint": deck_fingerprint,
                            "issues": legality_issues,
                        },
                    )
                deck.metadata["format_legality"] = {
                    "schema_version": 1,
                    "profile": "commander",
                    "status": "preview_override_confirmed",
                    "confirmation_fingerprint": legality_confirmation,
                    "issues": legality_issues,
                }
            preflight, prepared = await runtime.room_rules.review_submission(
                deck, retained_snapshots=runtime.retained_card_databases,
                checked_revision=(guest["guest_id"], body.saved_deck_id) if body.saved_deck_id else None,
            )
            saved = await asyncio.to_thread(
                runtime.store.save_deck, guest["guest_id"],
                room_id,
                deck,
                fingerprint=deck_fingerprint,
                preflight=preflight,
                followed_source=followed_source,
                saved_source_id=body.saved_deck_id or body.edited_deck_id,
                precon_source_id=body.precon_id,
            )
            runtime.room_rules.remember_deck(saved["deck_id"], prepared)
            if not has_integrity_blocker(preflight):
                runtime.warm_room_artwork(room_id)
                entries = [entry for entry in deck.entries
                           if entry.board in {"mainboard", "commander"} and entry.quantity > 0]
                cards = await asyncio.to_thread(
                    lambda: {name: runtime.card_db.lookup(name, fuzzy=False)
                             for name in dict.fromkeys(entry.name for entry in entries)},
                )
                images: CardImageCache = request.app.state.images
                runtime.spawn(
                    images.prefetch((cards[entry.name], entry.printing) for entry in entries),
                    name=f"deck-image-prefetch-{room_id}",
                )
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError, MoxfieldFetchError, DeckImportError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "deck": saved,
            "preflight": compact_deck_preflight(preflight),
            "format_legality": preflight["format_legality"],
        }

    @app.delete(
        "/api/v1/rooms/{room_id}/deck",
        dependencies=[Depends(_csrf)],
    )
    async def clear_deck(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room, previous = runtime.store.clear_deck(guest["guest_id"], room_id)
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room, "editor": editor(runtime, previous) if previous is not None else None}
