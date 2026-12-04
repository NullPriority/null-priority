"""Printed display rows for the current hand of one original seat."""

from collections import Counter
from dataclasses import dataclass, replace

from .card_printing import CardPrinting
from .model import GameState


@dataclass(frozen=True, slots=True)
class HandDisplayCard:
    name: str
    cid: str
    quantity: int
    printing: CardPrinting | None


def match_hand_display(state: GameState, seat: str) -> tuple[HandDisplayCard, ...] | None:
    player = state.players.get(seat)
    if player is None or not player.in_game or state.game_over:
        return None
    counts: Counter[tuple[str, str, CardPrinting | None]] = Counter()
    for object_id in player.zones["hand"]:
        card = state.cards[object_id]
        if card.zone != "hand" or card.owner != seat:
            continue
        printing = replace(card.printing, provider_id=None, faces=()) if card.printing else None
        counts[card.printed_name, card.oracle_id[:8], printing if printing and printing.to_dict() else None] += 1
    ordered = sorted(counts, key=lambda entry: (entry[0].casefold(), entry[0], entry[1], repr(entry[2])))
    return tuple(HandDisplayCard(name, cid, counts[name, cid, printing], printing) for name, cid, printing in ordered)
