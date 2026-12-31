from __future__ import annotations

"""Room deck submission and format confirmation."""

import asyncio
import hashlib
import json
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Response

from quorune import DeckDefinition, DeckLoader, deck_list_fingerprint
from quorune.deck import MoxfieldFetchError
from quorune.deck_imports import DeckImportError

from .browser_deck_input import DeckRequest, _browser_deck_input
from .deck_import_match import matching_imports
from .deck_library_routes import deck_editor_payload
from .deck_readiness import compact_deck_preflight, has_integrity_blocker
from .lobby_lifecycle import LEASE_RENEWAL, lobby_time, refresh_lobby_lease
from .room_admission import CommanderAdmission, SavedRevision, commander_issues
from .request_auth import _csrf, _guest, _runtime, _translate_store_error, private_no_store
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


def _validate_upload(
    loader: DeckLoader, deck: DeckDefinition, admission: CommanderAdmission | None = None,
    revision: SavedRevision | None = None,
) -> list[dict[str, Any]]:
    issues, legality_issues = (admission.check(loader, deck, revision) if admission is not None
                               else commander_issues(loader, deck))
    issues.extend(issue["message"] for issue in legality_issues if not issue.get("confirmable"))
    if issues:
        raise StoreConflict("; ".join(issues))
    return legality_issues


def _renew_occupied_lobby(store, room_id: str, guest_id: str) -> None:
    # Preserve the ordinary poll policy, including expiry, human membership
    # and observer restrictions. Never hold a write transaction during setup.
    with store._connection(write=True) as db:
        refresh_lobby_lease(db, room_id, guest_id, lobby_time(), preparing=True)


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


async def _resolve_deck_submission(
    loader: DeckLoader,
    runtime,
    guest_id: str,
    body: DeckRequest,
) -> tuple[DeckDefinition, Any]:
    shared_source = None
    precon_deck = None
    if body.precon_id:
        precon_deck = await asyncio.to_thread(runtime.precons.deck_for_play, body.precon_id, body.precon_commander)
    elif body.is_shared:
        shared_source = await asyncio.to_thread(body.shared_source, runtime.store, guest_id)
    review = body.review_import and body.import_visibility != "session" and not body.legality_confirmation
    matches = []
    if review and body.source_url:
        matches = await asyncio.to_thread(
            matching_imports, runtime.store, guest_id, source=body.source_url.strip(),
        )
    deck = await asyncio.to_thread(
        _browser_deck_input, loader, runtime.store, guest_id, body,
        followed_deck=shared_source.deck if shared_source is not None else None,
        precon_deck=precon_deck, refresh=bool(matches),
    )
    if review and body.decklist.strip():
        matches = await asyncio.to_thread(matching_imports, runtime.store, guest_id, deck=deck)
    if matches:
        raise HTTPException(409, detail={
            "code": "existing_deck_import", "message": "This deck is already in your library.",
            "deck": deck.to_dict(), "matches": matches,
        })
    return deck, shared_source


def _apply_legality_confirmation(
    deck: DeckDefinition,
    body: DeckRequest,
    legality_issues: list[dict[str, Any]],
    deck_fingerprint: str,
) -> None:
    if not legality_issues:
        return
    legality_confirmation = _legality_confirmation_fingerprint(deck_fingerprint, legality_issues)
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


def _warm_public_prints(runtime, room_id: str, deck: DeckDefinition) -> None:
    # Only a complete, shipped list can initiate downloads before the store
    # accepts it. Never prefetch an arbitrary import or a hidden assignment here.
    if runtime.room_artwork is not None and runtime.room_rules.is_public_preset(deck):
        runtime.spawn(runtime.room_artwork.warm_prints(room_id, deck), name="room-artwork-warmup")


def register_room_deck_routes(app: FastAPI) -> None:
    def editor(runtime, submitted: tuple[str | None, DeckDefinition]) -> dict[str, Any]:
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
        private_no_store(response)
        return editor(runtime, submitted)

    @app.put(
        "/api/v1/rooms/{room_id}/deck",
        dependencies=[Depends(_csrf), Depends(occupied_lobby_request)],
    )
    async def upload_deck(
        room_id: str,
        body: DeckRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            loader = DeckLoader(
                runtime.card_db,
                cache_dir=runtime.settings.game_root.parent / "deck-cache",
            )
            deck, shared_source = await _resolve_deck_submission(
                loader, runtime, guest["guest_id"], body,
            )
            revision = runtime.room_rules.revision_for(guest["guest_id"], deck, body.saved_deck_id, shared_source)
            _warm_public_prints(runtime, room_id, deck)
            legality_issues = await asyncio.to_thread(
                _validate_upload, loader, deck, runtime.room_rules.admission, revision,
            )
            deck_fingerprint = deck_list_fingerprint(deck)
            _apply_legality_confirmation(deck, body, legality_issues, deck_fingerprint)
            preflight, prepared = await runtime.room_rules.review_submission(
                deck, retained_snapshots=runtime.retained_card_databases,
                checked_revision=revision,
            )
            saved = await asyncio.to_thread(
                runtime.store.save_deck, guest["guest_id"], room_id, deck,
                fingerprint=deck_fingerprint, preflight=preflight,
                followed_source=shared_source,
                saved_source_id=body.saved_deck_id or body.edited_deck_id,
                precon_source_id=body.precon_id,
                import_visibility=body.import_visibility,
            )
            runtime.room_rules.remember_deck(saved["deck_id"], prepared, room_id=room_id, revision=revision)
            if not has_integrity_blocker(preflight):
                runtime.warm_room_artwork(room_id)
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
