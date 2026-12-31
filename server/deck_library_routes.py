"""Saved deck and card printing routes for the deck library."""

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response

from quorune import CardDatabase, DeckDefinition
from quorune.physical_face_layout import reference_faces
from quorune.util import normalize_card_name

from .data import CardImageCache
from .deck_discovery import add_commander_art
from .deck_workspace import register_deck_workspace_routes
from .local_print_routes import register_local_print_routes
from .precon_routes import register_precon_routes
from .request_auth import ORACLE_UUID_PATTERN, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreConflict, StoreNotFound


def editor_card_summary(card) -> dict[str, Any]:
    return {"cid": card.oracle_id[:8], "mana_cost": card.mana_cost,
            "mana_value": card.mana_value, "type_line": card.type_line, "color_identity": list(card.color_identity),
            "colors": list(card.presentation_face(0)["colors"]),
            "produced_mana": list(card.produced_mana)}


def _editor_card(database: CardDatabase, name: str):
    try:
        return database.lookup(name, fuzzy=False)
    except KeyError:
        return None


def deck_editor_payload(database: CardDatabase, definition: DeckDefinition) -> dict[str, Any]:
    cards = {
        name: editor_card_summary(card)
        for name in dict.fromkeys(entry.name for entry in definition.entries)
        if (card := _editor_card(database, name)) is not None
    }
    return {
        "deck": definition.to_dict(),
        "card_refs": {name: summary["cid"] for name, summary in cards.items()},
        "card_details": cards,
    }


def _register_printing_route(app: FastAPI) -> None:
    @app.get("/api/v1/me/deck-editor/printings")
    async def deck_editor_printings(
        request: Request,
        name: str = Query(min_length=1, max_length=200),
        page: int = Query(default=1, ge=1),
        include_other_languages: bool = Query(default=False),
        set_code: str = Query(default="", pattern=r"^(?:[a-z0-9]{2,10})?$"),
        sets_only: bool = Query(default=False),
        token_oracle_id: str | None = Query(default=None, pattern=ORACLE_UUID_PATTERN),
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        del guest  # Only signed-in guests can request a printing page.
        card = _editor_card(runtime.card_db, name)
        if token_oracle_id:
            try:
                token = runtime.card_db.by_oracle_id(token_oracle_id)
            except KeyError:
                token = None
            card = token if token is not None and token.layout in {"token", "double_faced_token"} and token.name == name else None
        if card is None:
            raise HTTPException(status_code=404, detail="This card name is unavailable in the current catalog")
        images: CardImageCache = request.app.state.images
        try:
            if sets_only:
                return {"sets": await images.printing_sets(card.oracle_id, include_other_languages=include_other_languages)}
            options = await images.printing_options(
                card.oracle_id, page, include_other_languages=include_other_languages, set_code=set_code,
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=502, detail="The printing lookup is temporarily unavailable") from exc
        return {"name": card.name, **editor_card_summary(card), **options}


def register_deck_library_routes(app: FastAPI) -> None:
    register_deck_workspace_routes(app, editor_card_summary)
    register_local_print_routes(app)
    register_precon_routes(app, editor_card_summary)
    _register_printing_route(app)

    @app.get("/api/v1/cards/reference")
    def card_reference(
        response: Response,
        name: str = Query(min_length=1, max_length=200),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        card = _editor_card(runtime.card_db, name)
        if card is None:
            raise HTTPException(status_code=404, detail="Card not found in the local catalog.")
        faces = reference_faces(card)
        normalized = normalize_card_name(name)
        selected = next((face["index"] for face in faces if normalize_card_name(face["name"]) == normalized), 0)
        response.headers["Cache-Control"] = "public, max-age=300"
        return {"oracle_id": card.oracle_id, "face": selected, "faces": faces}

    @app.get("/api/v1/me/decks")
    def saved_decks(
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        decks = runtime.store.saved_decks(guest["guest_id"])
        add_commander_art(decks, runtime.card_db)
        return {"decks": decks}

    @app.get("/api/v1/me/decks/{deck_id}")
    def saved_deck(
        deck_id: str,
        workspace: bool = False,
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            if workspace:
                summary, definition, primer = runtime.store.saved_deck_workspace(guest["guest_id"], deck_id)
            else:
                definition = runtime.store.saved_deck(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        return {
            **deck_editor_payload(runtime.card_db, definition),
            **({"summary": summary, "primer": primer} if workspace else {}),
        }

    @app.delete("/api/v1/me/decks/{deck_id}", dependencies=[Depends(_csrf)])
    def delete_saved_deck(
        deck_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, bool]:
        try:
            runtime.store.delete_saved_deck(guest["guest_id"], deck_id)
        except (StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"deleted": True}
