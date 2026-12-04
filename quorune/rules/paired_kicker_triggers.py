"""Two closed targeted results consuming an exact committed kicker option."""

import re
from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from .node_capability_shapes import targeted_exile_node_capabilities, targeted_return_to_hand_node_capabilities


CAPABILITY = "trigger.condition.source_spell_paired_kicker_price"
PRICE_CAPABILITY = "casting.kicker.paired_fixed_mana"
PRICE_FIELD = "paid_paired_kicker_prices"
TEMPLATE = "fixed-source-cast-paid-paired-kicker-target-v1"

_PRICE = re.compile(r"(?:\{[1-9][0-9]*\}|\{[WUBRGC]\})+")


def paired_kicker_trigger_condition(price):
    if type(price) is not str or _PRICE.fullmatch(price) is None:
        raise ValueError("A paired kicker trigger needs one canonical fixed mana price")
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": PRICE_FIELD, "op": "contains_any", "value": [price]},
    ]}


def _price_from_condition(condition):
    try:
        price, = condition["all"][2]["value"]
        return price if FrozenMap(condition) == FrozenMap(paired_kicker_trigger_condition(price)) else None
    except (ValueError, KeyError, TypeError, IndexError):
        return None


def paired_kicker_trigger_dependencies(effects, target_schema):
    if not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int:
        return ()
    exclusion = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                 "controller_relation": "opponent"}
    if FrozenMap(target_schema) == FrozenMap({**exclusion, "types_any": ["artifact", "enchantment"]}):
        operation = targeted_exile_node_capabilities
        mechanic = "exile"
    elif FrozenMap(target_schema) == FrozenMap({**exclusion, "types_any": ["creature"]}):
        operation = targeted_return_to_hand_node_capabilities
        mechanic = "return-to-owner-hand"
    else:
        return ()
    result = operation(effects=effects, target_schema=target_schema, mechanic_ids=(mechanic, "cr-115-targets"))
    return (CAPABILITY, PRICE_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
            "trigger.placement.apnap", *result) if result else ()


def paired_kicker_trigger_program_dependencies(program, subscriptions):
    from .spell_cast_events import _uses_cast_condition_field

    if (CAPABILITY not in program.capability_dependencies
            and not _uses_cast_condition_field(program.event_condition, PRICE_FIELD)):
        return ()
    price = _price_from_condition(program.event_condition)
    dependencies = paired_kicker_trigger_dependencies(program.effects, program.target_schema)
    if (price is None or not dependencies or subscriptions is not None
            or (program.event, program.active_zone) != ("spell.cast", "stack")
            or not {"intervening_condition", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Paid paired kicker requires the original self-cast and exactly one supported result")
    return dependencies


def recheck_source_paired_kicker(program, context, *, controller, source_object_id):
    from ..paired_kicker import paired_kicker_paid_prices

    price = _price_from_condition(program.event_condition)
    if (price is None or context.get("event") != "spell.cast" or not source_object_id
            or context.get("object_id") != source_object_id or context.get("controller") != controller
            or type(context.get("stack")) is not str or not context["stack"]):
        raise ValueError("Paired kicker lost its original source cast")
    receipt = context.get("paired_kicker_paid")
    if receipt is None:
        return False
    paid_prices = paired_kicker_paid_prices(receipt)
    if context.get("kicked") is not True or tuple(context.get(PRICE_FIELD) or ()) != tuple(paid_prices):
        raise ValueError("Paired kicker changed its retained payment fact")
    return price in paid_prices
