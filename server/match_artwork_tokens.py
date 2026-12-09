from __future__ import annotations

"""Match a visible token only to approved artwork from its originating deck."""

from dataclasses import replace

from quorune.carddb import token_art_key

from .deck_tokens import resolve_saved_deck_card
from .store import StoreNotFound


def catalog_token_art_key(record) -> str:
    return token_art_key(
        record.type_line, record.power, record.toughness, record.colors, record.keywords,
    )


def _token_artwork_oracles(runtime_store, artwork_store, cards, game, subject, deck):
    if deck is None:
        return
    revisions = artwork_store.selected_revisions(game, {subject.seat: deck})
    selected = artwork_store.preload_faces({subject.seat: deck}, revisions, deck.owner)
    seen = set()
    for face in selected:
        oracle = face["oracle"]
        if face["face"] != 0 or oracle in seen:
            continue
        seen.add(oracle)
        try:
            record = cards.by_oracle_id(oracle)
        except KeyError:
            continue
        if record.layout == "token" and catalog_token_art_key(record) == subject.token_key:
            yield record
    try:
        definition = runtime_store.saved_deck(deck.owner, deck.deck_id)
    except StoreNotFound:
        return
    for entry in definition.entries:
        if entry.board != "tokens":
            continue
        record = resolve_saved_deck_card(cards, entry)
        if record is not None and record.oracle_id not in seen and catalog_token_art_key(record) == subject.token_key:
            seen.add(record.oracle_id)
            yield record


def match_token_artwork(runtime_store, artwork_store, cards, game, subject, deck, image_for_subject):
    for record in _token_artwork_oracles(runtime_store, artwork_store, cards, game, subject, deck):
        image = image_for_subject(replace(subject, oracle=record.oracle_id))
        if image is not None:
            return record, image
    return None
