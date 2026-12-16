"""Closed price and scope for a named-counter-funded creature return."""

from ..replacement.immutable import thaw_value
from .activation_counter_cost import ANNOUNCED_NAMED_COUNTER_COST_VERSION, SourceCounterRemovalCost, announced_named_counter_cost


def exact_named_counter_bounce_price(cost):
    price = thaw_value(cost)
    if not isinstance(price, dict):
        return False
    try:
        typed = SourceCounterRemovalCost.from_dict(price["source_counter_removal_cost"])
    except (TypeError, ValueError, KeyError):
        return False
    if typed.schema_version != ANNOUNCED_NAMED_COUNTER_COST_VERSION:
        return False
    expected = {
        "text": f"{{1}}, {{T}}, Remove X {typed.counter_name} counters from this creature",
        "mana": {"GENERIC": 1, **dict.fromkeys("WUBRGC", 0)},
        "complex_symbols": [], "tap_source": True, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": typed.to_dict(), "choices": [], "uncompiled_costs": [],
    }
    return (price == expected and all(type(price[key]) is type(value) for key, value in expected.items())
            and all(type(amount) is int for amount in price["mana"].values()))


def validate_named_counter_bounce_ability(ability):
    if announced_named_counter_cost(ability) is None:
        return
    from .storage_mana import colors
    if colors(ability):
        return
    if (
        ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed
        or ability.activation_conditions or ability.announced_x_symbols is not None or not ability.tap_source
        or dict(ability.mana) != {"GENERIC": 1, **dict.fromkeys("WUBRGC", 0)}
        or any((ability.untap_source, ability.discard_source, ability.sacrifice_source, ability.exile_source,
                ability.life_payment, ability.energy_payment, ability.choices, ability.uncompiled_costs,
                ability.complex_symbols, ability.mana_cost_options, ability.waterbend, ability.random_discard_payment))
        or ability.loyalty_delta is not None
    ):
        raise ValueError("Announced named counters require one ordinary tap and fixed mana activation")
