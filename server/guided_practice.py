"""Fixed, legal lesson decks and a small opening guard for practice games."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.deck import DeckDefinition, DeckEntry


DUEL = "meridian-duel-v1"
TABLE = "meridian-table-v1"
COURSES = {DUEL: "duel", TABLE: "table"}
SEED = 720

# The order belongs to this lesson version. A normal engine shuffle deals
# the opening hand. There is no edit to the library or the game record.
_TIMBER = (
    "Llanowar Elves", "Elvish Mystic", "Fyndhorn Elves", "Arbor Elf", "Sakura-Tribe Elder",
    "Rampant Growth", "Cultivate", "Kodama's Reach", "Explosive Vegetation", "Wood Elves",
    "Farhaven Elf", "Druid of the Cowl", "Elvish Visionary", "Wall of Blossoms", "Garruk's Packleader",
    "Garruk's Uprising", "Beast Whisperer", "Harmonize", "Return of the Wildspeaker",
    "Shamanic Revelation", "Hunter's Insight", "Llanowar Visionary", "Rabid Bite", "Bite Down",
    "Prey Upon", "Naturalize", "Return to Nature", "Broken Wings", "Beast Within", "Reclamation Sage",
    "Giant Growth", "Titanic Growth", "Snakeskin Veil", "Overrun", "Colossal Dreadmaw",
    "Rumbling Baloth", "Vorstclaw", "Craw Wurm", "Gigantosaurus", "Leatherback Baloth", "Baloth Gorger",
    "Pelakka Wurm", "Terastodon", "Blanchwood Armor", "Garruk's Companion", "Silverback Shaman",
    "Nessian Courser", "Centaur Courser", "Thorn Elemental", "Bristling Boar", "Llanowar Tribe",
    "Ghalta, Primal Hunger", "Rampaging Baloths", "Greater Sandwurm", "Colossal Majesty",
    "Runeclaw Bear", "Sedge Scorpion", "Duskdale Wurm", "Giant Spider",
)


def student_deck() -> DeckDefinition:
    leader = "Goreclaw, Terror of Qal Sisma"
    return DeckDefinition("Tall Timber", [
        DeckEntry(leader, 1, "commander"), DeckEntry("Forest", 99 - len(_TIMBER)),
        *(DeckEntry(name, 1) for name in _TIMBER),
    ], [leader])


def opponent_decks(recipe: str) -> tuple[DeckDefinition, ...]:
    if recipe not in COURSES:
        raise ValueError("Unknown lesson")
    seats = [("Krenko, Mob Boss", "Mountain", "Goblin Piker")]
    if recipe == TABLE:
        seats += [("Ayara, First of Locthwain", "Swamp", "Walking Corpse"),
                  ("Talrand, Sky Summoner", "Island", "Coral Merfolk")]
    return tuple(_opponent(seat, *cards) for seat, cards in zip("BCD", seats))


def _opponent(seat: str, commander: str, land: str, creature: str) -> DeckDefinition:
    import random

    # One simple creature and no complex triggers. Put it in the ordered
    # deck at an index that will be in this seat's seeded opening seven.
    order = list(range(99))
    random.Random(f"{SEED}|{seat}|initial").shuffle(order)
    split = order[-1]
    entries = [DeckEntry(commander, 1, "commander")]
    if split:
        entries.append(DeckEntry(land, split))
    entries.append(DeckEntry(creature, 1))
    if split < 98:
        entries.append(DeckEntry(land, 98 - split))
    return DeckDefinition(f"Practice {seat}", entries, [commander])


def lesson_action_allowed(state: Any, kind: str, offer: Mapping[str, Any], *, card_db: CardDatabase | None = None) -> bool:
    """Narrow the opening offers, never create or execute an action."""
    action = offer.get("action")
    if action == "concede":
        return True
    if kind == "mulligan.declare":
        return action == "keep"
    if kind != "priority" or state.turn_sequence != 1 or state.active_player != "A":
        return True
    if state.phase != "precombat_main" or state.stack:
        return True
    if card_db is None:
        return False

    # The seeded opening has one basic land type and a single one-green
    # creature. Use printed characteristics only to narrow issued actions.
    def opening_role(card):
        record = card_db.by_oracle_id(card.oracle_id)
        types, _, supertypes = type_parts(record.type_line)
        if "land" in types and "basic" in supertypes:
            return "land"
        if "creature" in types and record.mana_cost == "{G}":
            return "creature"
        return None

    roles = {opening_role(card) for card in state.cards.values()
             if card.zone == "battlefield" and card.controller == "A" and card.owner == "A" and not card.is_token}
    if "creature" in roles:
        return True
    if "land" not in roles:
        return action == "play_land"
    if not state.players["A"].mana_pool.get("G"):
        return action == "activate" and offer.get("mana_ability") is True
    return action == "cast" and any(card.ref == offer.get("card") and card.zone == "hand"
                                    and card.owner == "A" and opening_role(card) == "creature"
                                    for card in state.cards.values())
