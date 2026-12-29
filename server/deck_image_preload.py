"""Original print previews from the submitted list, never from a shuffled library."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import PurePosixPath
from typing import Iterable, Iterator
from urllib.parse import urlencode, urlparse

from quorune.card_printing import CardPrinting
from quorune.carddb import CardDatabase, CardRecord, pinned_catalog_reads
from quorune.deck import DeckDefinition
from quorune.util import normalize_card_name

from .codex_seat_config import LOCAL_AI_MODEL
from .deck_discovery import public_deck_row
from .deck_tokens import _links, resolve_saved_deck_card
from .match_artwork_tokens import catalog_token_art_key


def submitted_lists(store, room: str, *, viewer: str | None) -> dict[str, tuple[str, DeckDefinition]]:
    """Only the server cache can request every seat. A client gets its own submissions."""
    with store._connection() as db:
        db.execute("BEGIN")
        rows = db.execute("""
            SELECT s.seat, d.deck_id, d.definition_json,
                   json_extract(d.preflight_json, '$.primer_followed_deck_id') AS shared_source
            FROM room_seats s
            JOIN rooms r ON r.room_id = s.room_id
            JOIN decks d ON d.deck_id = s.deck_id AND d.owner_guest_id = s.guest_id
            LEFT JOIN room_codex_seats ai ON ai.room_id = s.room_id AND ai.seat = s.seat
            LEFT JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = :viewer
            WHERE s.room_id = :room AND (
                (:viewer IS NULL AND s.ready = 1)
                OR (m.spectator = 0 AND s.guest_id = :viewer)
                OR (m.guest_id = r.owner_guest_id AND ai.model = :local
                    AND json_extract(d.preflight_json, '$.local_ai_submitter') = :viewer)
            )
            ORDER BY s.seat
        """, {"room": room, "viewer": viewer, "local": LOCAL_AI_MODEL}).fetchall()
        if viewer is not None:
            rows = [row for row in rows if row["shared_source"] is None
                    or public_deck_row(db, row["shared_source"]) is not None]
    return {row["seat"]: (row["deck_id"], DeckDefinition.from_dict(json.loads(row["definition_json"])))
            for row in rows}


def _accessories(catalog: CardDatabase, records: Iterable[CardRecord]) -> Iterator[CardRecord]:
    """Use only linked token shapes and exact emblem names in the pinned catalog."""
    tokens: dict[tuple[str, str], set[str]] = {}
    emblems = set()
    for card in records:
        if card.layout in {"token", "double_faced_token", "emblem"}:
            continue
        for link in _links(card.raw):
            tokens.setdefault((link.name, link.type_line), set()).add(link.printing_id)
        # Compact catalogs keep token links but omit emblem relationships.
        for name in (card.name, *(face.get("name") for face in card.faces)):
            if name:
                emblems.add(f"{name} Emblem")
    names = sorted({normalize_card_name(name) for name in emblems} |
                   {normalize_card_name(name) for name, _ in tokens})
    if not names:
        return
    # A producer may reference an alternate printing absent from the compact
    # catalog. Keep the distinct matching shapes so the renderer can use its
    # normal token_art key. Never fetch a missing relationship from the network.
    rows = catalog.connection.execute("""
        SELECT oracle_id, layout, name, type_line FROM cards
        WHERE normalized_name IN (SELECT value FROM json_each(?))
          AND layout IN ('token', 'emblem')
        ORDER BY oracle_id
    """, (json.dumps(names),))
    variants: dict[tuple[str, str], list[str]] = {}
    for row in rows:
        key = (row["name"], row["type_line"])
        if row["layout"] == "emblem" and row["name"] in emblems:
            yield catalog.by_oracle_id(row["oracle_id"])
        elif row["layout"] == "token" and key in tokens:
            variants.setdefault(key, []).append(row["oracle_id"])
    for key, oracles in variants.items():
        selected = oracles
        if len(oracles) > 1:
            printings = {
                PurePosixPath(urlparse(url).path).stem: oracle
                for oracle in oracles for image in catalog.image_uris(oracle)
                if (url := image["png"] or image["normal"])
            }
            if tokens[key] <= printings.keys():
                selected = sorted({printings[printing] for printing in tokens[key]})
        for oracle in selected:
            yield catalog.by_oracle_id(oracle)


def deck_images(catalog: CardDatabase, deck: DeckDefinition) -> list[tuple[CardRecord, CardPrinting | None]]:
    cards = []
    with pinned_catalog_reads(catalog):
        for entry in deck.entries:
            if entry.board not in {"mainboard", "commander", "companion", "tokens"} or entry.quantity <= 0:
                continue
            try:
                card = (resolve_saved_deck_card(catalog, entry) if entry.board == "tokens"
                        else catalog.lookup(entry.name, fuzzy=False))
            except KeyError:
                continue
            if card is not None:
                cards.append((card, entry.printing))
        accessories = list(_accessories(catalog, (card for card, _ in cards)))
    cards.extend((record, None) for record in accessories)
    return cards


@dataclass(frozen=True, slots=True)
class OriginalImage:
    oracle: str
    face: int
    printing: CardPrinting | None = None
    token_name: str | None = None
    token_art: str | None = None

    def preview_url(self) -> str:
        query = {"size": "png", "face": str(self.face), "preview": "true", "preview_width": "976"}
        prefix = self.oracle[:8]
        if self.token_name:
            prefix = "token"
            query.update(token_name=self.token_name, token_art=self.token_art)
        elif self.printing:
            if self.printing.set_code and self.printing.collector_number:
                query.update(edition=self.printing.set_code, collector=self.printing.collector_number)
                if self.printing.language:
                    query["language"] = self.printing.language
            else:
                query["printing"] = self.printing.scryfall_id
            query["fallback"] = "true"
        return f"/api/v1/cards/{prefix}/image?{urlencode(query)}"


def original_images(card: CardRecord, printing: CardPrinting | None) -> Iterator[OriginalImage]:
    """Use the same identities and printing precedence as the tabletop."""
    if printing and printing.set_code and printing.collector_number:
        printing = CardPrinting(set_code=printing.set_code, collector_number=printing.collector_number,
                                language=printing.language)
    elif printing:
        printing = CardPrinting(scryfall_id=printing.scryfall_id) if printing.scryfall_id else None
    for face in range(len(card.faces) or 1):
        if face == 0 and card.layout in {"token", "double_faced_token"}:
            name = card.name if card.name.endswith(" Token") else card.name + " Token"
            yield OriginalImage(card.oracle_id, face, token_name=name, token_art=catalog_token_art_key(card))
        else:
            yield OriginalImage(card.oracle_id, face, printing)
