from __future__ import annotations

"""Ordered counters and an independently optional spell's current power toll."""

from ..native_rules import native
from ..public_characteristic_aggregate_model import (
    CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec,
)
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .effect_shape_walkers import contains_nested_key
from .stack_controller_payment_cost import (
    MANA_PAYMENT_KEYS, STACK_CONTROLLER_PAYMENT_CAPABILITY, STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION,
    StackControllerPaymentCost,
)


FIELD = "counter_power_tax_original_step"
CAPABILITY = "stack.counter.toll_after_announced_creature_counters"
TEMPLATE = "announced-creature-counters-then-greatest-powered-stack-toll-v1"
AGGREGATE = PublicCharacteristicAggregateSpec("power", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY)
AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, schema_version=3, aggregate=AGGREGATE)
SCOPED_CREATURE = "$target_group.clause_0.0"
SCOPED_SPELL = "$target_group.clause_1.0"
SCOPED_PAYER = "$target_group.clause_1.current_controller.0"


def counter_power_tax_schema():
    return {"groups": [
        {"id": "clause_0", "min": 1, "max": 1, "zones": ["battlefield"], "categories": ["permanent"],
         "types_any": ["creature"], "controller_relation": "you"},
        {"id": "clause_1", "min": 0, "max": 1, "zones": ["stack"], "categories": ["spell"]},
    ]}


def counter_power_tax_effects():
    cost = {**dict.fromkeys(MANA_PAYMENT_KEYS, 0), "GENERIC": AMOUNT.to_dict()}
    return (
        {"op": "place_counters", "card": SCOPED_CREATURE, "counter": "+1/+1",
         "amount": CastXAmountSpec().to_dict(), "source": "$source", FIELD: 1},
        {"op": "counter_unless_pay", "schema_version": STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION,
         "stack": SCOPED_SPELL, "player": SCOPED_PAYER, "cost": cost},
    )


def counter_power_tax_dependencies():
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    payment = StackControllerPaymentCost(counter_power_tax_effects()[1]["cost"], STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION)
    first, _ = counter_power_tax_schema()["groups"]
    creature = {key: value for key, value in first.items() if key not in {"id", "min", "max"}}
    return tuple(dict.fromkeys((
        CAPABILITY, "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
        "stack.counter.effect", STACK_CONTROLLER_PAYMENT_CAPABILITY,
        "target.revalidate_resolution", *direct_target_predicate_capabilities({**creature, "count": 1}),
        DECLARED_AMOUNT_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, *payment.capabilities,
    )))


def _validate_counter_power_tax_program(program):
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or len(program.effects) != 2 or program.handlers or program.trigger_limit is not None
            or program.event_condition is not None or program.cost_schema is not None
            or program.provenance.get("template_id") != TEMPLATE
            or FrozenMap(program.target_schema or {}) != FrozenMap(counter_power_tax_schema())
            or type(program.effects[0].get(FIELD)) is not int
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, counter_power_tax_effects()))):
        raise ValueError("A counter-power toll requires the exact two original target groups and result order")
    return counter_power_tax_dependencies()


def is_closed_counter_power_tax_program(program):
    if CAPABILITY not in program.capability_dependencies:
        return False
    try:
        return set(_validate_counter_power_tax_program(program)) <= set(program.capability_dependencies)
    except (TypeError, ValueError, KeyError):
        return False


def counter_power_tax_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if program.requires_arbiter:
        raise ValueError("A counter-power toll requires its original trusted spell")
    return _validate_counter_power_tax_program(program)


def prepared_power_tax_counter_step(host, item, raw_effect, *, instruction_pointer):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (not native.counter_power_tax_frame(item, instruction_pointer)
            or program is None or CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program)
            or not counter_power_tax_program_dependencies(program)
            or FrozenMap(raw_effect) != FrozenMap(program.effects[0])):
        raise ValueError("The announced counter placement lost its original resolving spell")
    amount = host._semantic_value(raw_effect["amount"], item)
    if amount == 0:
        return None
    bound = host._semantic_value(
        {**{key: value for key, value in raw_effect.items() if key != FIELD}, "amount": amount}, item,
    )
    return bound if bound["card"] is not None else None
