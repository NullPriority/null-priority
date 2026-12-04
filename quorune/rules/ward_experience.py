"""Bind an authenticated Ward occurrence to its ordinary mana offer."""

from ..errors import GameRuleError
from ..trigger_participation import WARD_EXPERIENCE_VERSION, WardSpec


def ward_price_on_resolution(players, item):
    price = dict(item.context["ward_spec"])
    if price.get("schema_version") != WARD_EXPERIENCE_VERSION:
        return price

    from _quorune_rules_native import experience_ward_generic_price

    declaration = WardSpec.from_dict(price)
    controller = players.get(item.controller)
    if not declaration.experience_cost or controller is None:
        raise GameRuleError("Experience Ward requires its original trigger controller.")
    quote = experience_ward_generic_price(controller.counters.get("experience", 0))
    if quote is None:
        raise GameRuleError("Experience Ward requires a nonnegative count.")
    return WardSpec(generic_cost=quote).to_dict()
