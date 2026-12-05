"""Read current recipient facts and compute excess from committed damage."""

from dataclasses import dataclass

from _quorune_rules_native import committed_lethal_excess, committed_permanent_damage_totals

from .errors import GameRuleError
from .object_predicate import ObjectQuerySpec
from .replacement.immutable import FrozenMap
from .rules.committed_quantity_followups import CommittedQuantityFollowup


EXCESS_TRAMPLE_FIELD = "committed_excess_power_and_trample_version"
EXCESS_TRAMPLE_CAPABILITY = "damage.result.committed_excess_power_and_trample"
EXCESS_TRAMPLE_MECHANIC = "committed-excess-power-and-trample"
EXCESS_TRAMPLE_TEMPLATE = "damage-targeted-creature-committed-excess-power-and-trample-v1"


@dataclass(frozen=True, slots=True)
class RecipientExcessDamage:
    object_id: str
    logical_object_id: str
    amount: int


def committed_recipient_excess(host, events):
    """Read the post-prevention, pre-damage state for each finalized recipient."""
    results = []
    for object_id, logical_id, dealt, has_deathtouch in committed_permanent_damage_totals(events):
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.logical_object_id != logical_id:
            raise ValueError("Committed damage excess lost its original recipient")
        data = host._effective_card_data(card)
        types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        creature = None
        if "creature" in types:
            creature = (host._numeric_stat(object_id, "toughness"), card.marked_damage, card.deathtouch_damage)
        loyalty = card.counters.get("loyalty", 0) if "planeswalker" in types else None
        defense = card.counters.get("defense", 0) if "battle" in types else None
        amount = committed_lethal_excess(dealt, creature, loyalty, defense, has_deathtouch)
        if amount is not None:
            results.append(RecipientExcessDamage(object_id, logical_id, amount))
    return tuple(results)


def excess_trample_followup(actor, amount):
    if type(amount) is not int or amount < 0:
        raise GameRuleError("Committed excess must be a nonnegative quantity")
    return CommittedQuantityFollowup((FrozenMap({
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": ObjectQuerySpec(
            zones=("battlefield",), controller=actor, types_all=("creature",),
        ).to_dict(),
        "power": amount, "toughness": 0, "keywords": ["Trample"],
    }),))
