"""Read-only commander choices for an already resolved official precon."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

from quorune.carddb import CardDatabase
from quorune.commander_pairing import validated_commander_counts
from quorune.deck import DeckDefinition, DeckLoader


def _swapped(card_db: CardDatabase, deck: DeckDefinition, name: str) -> DeckDefinition:
    # Only exact main-deck names can identify an alternate. A submitted
    # alias, token, companion or card from another precon cannot add a slot.
    candidates = [row for row in deck.entries if row.board == "mainboard" and row.name == name]
    if len(candidates) != 1 or candidates[0].quantity != 1:
        raise ValueError("Choose one of this precon's eligible alternate commanders")
    candidate = candidates[0]
    promoted = replace(candidate, board="commander")
    # A cheap designation check avoids validating the entire list for
    # every ineligible spell, land and ordinary creature in the catalog.
    seed = DeckDefinition(deck.name, [promoted], [name])
    validated_commander_counts(card_db, None, seed, strict_profile="commander_review")
    rows = [
        promoted if row is candidate else replace(row, board="mainboard") if row.board == "commander" else row
        for row in deck.entries
    ]
    selected = replace(deck, entries=rows, commanders=[name], commander_pairing=None, color_declaration=None)
    validated_commander_counts(card_db, None, selected, strict_profile="commander_review")
    issues = DeckLoader(card_db).validate_commander_deck(selected)
    if issues:
        raise ValueError(issues[0])
    return selected


def alternate_commanders(card_db: CardDatabase, deck: DeckDefinition) -> list[str]:
    """List legal single-card replacements in the canonical entry order."""
    options = []
    with card_db.pinned_reads():
        for entry in deck.entries:
            if entry.board != "mainboard" or entry.quantity != 1 or entry.name in deck.commanders:
                continue
            try:
                _swapped(card_db, deck, entry.name)
            except (KeyError, ValueError):
                continue
            options.append(entry.name)
    return options


def select_precon_commander(card_db: CardDatabase, deck: DeckDefinition, commander: str | None) -> DeckDefinition:
    """Resolve again at submission and isolate all mutable rows and metadata."""
    if commander is None or deck.commanders == [commander]:
        return deepcopy(deck)
    with card_db.pinned_reads():
        try:
            selected = _swapped(card_db, deck, commander)
        except (KeyError, ValueError) as exc:
            raise ValueError("Choose one of this precon's eligible alternate commanders") from exc
    return deepcopy(selected)
