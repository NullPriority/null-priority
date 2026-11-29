"""The exact ordered tap and stun result that uses the ordinary minus-X cost."""

from collections.abc import Mapping

from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap
from .linked_loyalty_exile_model import LOYALTY_X_CAPABILITY


CAPABILITY = "counter.producer.announced_loyalty_stun"
DEPENDENCIES = (
    CAPABILITY, LOYALTY_X_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
    "permanent.tap.effect", "counter.producer.fixed_effect", "target.revalidate_resolution",
)
TEMPLATE = "loyalty-x-tap-and-stun-v1"
MECHANIC = "loyalty-x-tap-and-stun"


def announced_stun_target():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["artifact", "creature"]}


def announced_stun_effects():
    return (
        {"op": "tap", "card": "$target.0"},
        {"op": "place_counters", "card": "$target.0", "counter": "stun",
         "amount": CastXAmountSpec().to_dict(), "source": "$source"},
    )


def announced_stun_activation_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from .linked_loyalty_exile_shapes import _linked_loyalty_cost_is_closed

    if (MECHANIC not in mechanics or active_zone != "battlefield" or len(effects) != 2
            or not _linked_loyalty_cost_is_closed(cost_schema, "choose")
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != FrozenMap(announced_stun_target())):
        return ()
    amount = effects[1].get("amount")
    if (not isinstance(amount, Mapping) or type(amount.get("schema_version")) is not int
            or type(amount.get("coefficient")) is not int
            or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, announced_stun_effects()))):
        return ()
    return DEPENDENCIES


def announced_stun_runtime_dependencies(program):
    from .linked_loyalty_exile_shapes import has_plain_loyalty_catalog

    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and program.provenance.get("template_id") != TEMPLATE):
        return ()
    required = announced_stun_activation_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not required or program.provenance.get("template_id") != TEMPLATE
            or not has_plain_loyalty_catalog(program, require_semantic_key=True)):
        raise ValueError("Announced stun requires its complete original minus-X activation")
    return required


def is_closed_announced_stun_program(program):
    try:
        required = announced_stun_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
