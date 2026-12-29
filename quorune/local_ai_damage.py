"""Visible outgoing damage modifiers and attack triggers, applied per damage event."""
from __future__ import annotations

from .local_ai_observation import number


def _sources(board):
    if not hasattr(board, "_damage_effects"):
        board._damage_effects = {
            seat: tuple((card, data) for card in cards for data in card.get("forecast", {}).values()
                        if "damage_multiplier" in data or "damage_per_attack" in data or data.get("prevent_half"))
            for seat, cards in board.boards.items()
        }
    return board._damage_effects


def modifier(board, source, seat, *, combat):
    """For multiple effects, use the smaller ordering estimate. Never resolve a rules choice."""
    multiplier, extra = 1, 0
    for _, note in _sources(board).get(seat, ()):
        if "damage_multiplier" not in note:
            continue
        if note.get("combat_only") is not None and note["combat_only"] != combat:
            continue
        if not set(note.get("damage_colors", ())).issubset(source.get("colors", ())):
            continue
        multiplier *= note["damage_multiplier"]
        extra += note["damage_extra"]
    return multiplier, extra


def shield(board, seat):
    return sum(bool(n.get("prevent_half")) for _, n in _sources(board).get(seat, ()))


def damage_engine(board, card):
    """Value a lasting prevention or amplifier from the visible damage it changes."""
    notes = tuple(card.get("forecast", {}).values())
    saving = 0.
    if any(n.get("prevent_half") for n in notes):
        incoming = max((sum((number(c.get("p")) + 1) // 2 for c in group)
                        for s, group in board.boards.items() if s != board.seat), default=0)
        saving = min(16., 3. * incoming) + 4
    if any(n.get("damage_multiplier", 1) > 1 or n.get("damage_extra", 0) for n in notes):
        saving += min(10., 1.5 * board.future_damage[board.seat])
    return saving


def dealt(amount, multiplier=1, extra=0):
    return amount * multiplier + extra if amount > 0 else 0


def on_declaration(board, seat, refs):
    """Only triggers for the controller's own declared attackers against a player."""
    result = 0
    for permanent, note in _sources(board).get(seat, ()):
        if (note.get("trigger") != "creature.attacks" or not note.get("controller_event")
                or "damage_per_attack" not in note):
            continue
        maximum = note.get("maximum_attacker_power")
        count = sum((not note.get("self_only") or permanent["id"] == ref)
                    and (maximum is None or number(board.cards[ref].get("p")) <= maximum)
                    for ref in refs)
        result += count * dealt(note["damage_per_attack"], *modifier(board, permanent, seat, combat=False))
    return result
