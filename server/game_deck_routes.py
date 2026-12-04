from __future__ import annotations

from collections.abc import Callable, Iterable
from sqlite3 import DatabaseError
from typing import Annotated, Any, Protocol

from fastapi import Depends, FastAPI, HTTPException, Path, Response

from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition

from .deck_discovery import _public_printing
from .request_auth import RequestRuntime, _guest, _runtime
from .store import StoreForbidden


class GameDeckRuntime(RequestRuntime, Protocol):
    def _database_for_game(self, game_id: str) -> CardDatabase: ...


def _card_details(
    runtime: GameDeckRuntime, game_id: str, names: Iterable[str],
    card_summary: Callable[[CardRecord], dict[str, Any]],
) -> dict[str, Any]:
    details: dict[str, Any] = {}
    try:
        database = runtime._database_for_game(game_id)
        for name in dict.fromkeys(names):
            try:
                details[name] = card_summary(database.lookup(name, fuzzy=False))
            except KeyError:
                continue
    except (OSError, ValueError, DatabaseError):
        # The frozen list is available even if the record or its catalog is not.
        pass
    return details


def submitted_deck_display(
    runtime: GameDeckRuntime, game_id: str, deck: DeckDefinition,
    card_summary: Callable[[CardRecord], dict[str, Any]],
) -> dict[str, Any]:
    entries = [
        {"name": entry.name, "quantity": entry.quantity, "board": entry.board,
         "printing": _public_printing(entry.printing) or None}
        for entry in deck.entries if entry.board in {"commander", "mainboard", "companion"}
    ]
    return {
        "deck": {"name": deck.name, "commanders": deck.commanders, "entries": entries},
        "card_details": _card_details(runtime, game_id, (entry["name"] for entry in entries), card_summary),
    }


def register_game_deck_routes(
    app: FastAPI, card_summary: Callable[[CardRecord], dict[str, Any]],
) -> None:
    @app.get("/api/v1/games/{game_id}/my-deck")
    def submitted_deck(
        game_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
        response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: GameDeckRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            _, deck_id, deck = runtime.store.game_submitted_deck(game_id, guest["guest_id"])
        except StoreForbidden as exc:
            raise HTTPException(403, "Only seated players can view their submitted deck.") from exc
        response.headers["Cache-Control"] = "private, no-store"
        result = submitted_deck_display(runtime, game_id, deck, card_summary)
        primer = runtime.store.submitted_deck_primer(game_id, guest["guest_id"], deck_id)
        if primer:
            result["primer"] = primer
        return result

    @app.get("/api/v1/games/{game_id}/deck-primers")
    def game_deck_primers(
        game_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
        guest: dict[str, Any] = Depends(_guest),
        runtime: GameDeckRuntime = Depends(_runtime),
    ) -> dict[str, list[dict[str, str]]]:
        try:
            return {"primers": runtime.store.opposing_deck_primers(game_id, guest["guest_id"])}
        except StoreForbidden as exc:
            raise HTTPException(403, str(exc)) from exc
