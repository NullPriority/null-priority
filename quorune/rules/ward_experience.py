"""Bind an authenticated Ward occurrence to its ordinary payment offer."""

from ..errors import GameRuleError
from ..trigger_participation import (
    WARD_EXPERIENCE_VERSION,
    WARD_SOURCE_POWER_LIFE_VERSION,
    WardSpec,
)


def _source_power_value(host, item) -> int:
    power = item.context.get("source_power")
    if host is not None:
        source = host.state.cards.get(item.source_object_id)
        if (
            source is not None
            and source.zone == "battlefield"
            and source.logical_object_id == item.context.get("source_logical_object_id")
        ):
            raw_power = host._effective_card_data(source).get("power")
            if type(raw_power) is int:
                power = raw_power
            elif isinstance(raw_power, str) and raw_power.lstrip("-").isdigit():
                power = int(raw_power)
    if type(power) is not int:
        raise GameRuleError("Source-power Ward requires a known integer power.")
    return max(0, power)


def ward_price_on_resolution(players, item, *, host=None):
    price = dict(item.context["ward_spec"])
    version = price.get("schema_version")
    if version == WARD_SOURCE_POWER_LIFE_VERSION:
        declaration = WardSpec.from_dict(price)
        if not declaration.source_power_life:
            raise GameRuleError("Source-power Ward requires its closed fragment.")
        amount = _source_power_value(host, item)
        if amount > 0:
            return WardSpec(life_payment=amount).to_dict()
        return WardSpec(
            schema_version=WARD_SOURCE_POWER_LIFE_VERSION,
            source_power_life=True,
        ).to_dict()
    if version != WARD_EXPERIENCE_VERSION:
        return price

    from ..native_rules import native
    experience_ward_generic_price = native.experience_ward_generic_price

    declaration = WardSpec.from_dict(price)
    controller = players.get(item.controller)
    if not declaration.experience_cost or controller is None:
        raise GameRuleError("Experience Ward requires its original trigger controller.")
    quote = experience_ward_generic_price(controller.counters.get("experience", 0))
    if quote is None:
        raise GameRuleError("Experience Ward requires a nonnegative count.")
    return WardSpec(generic_cost=quote).to_dict()
