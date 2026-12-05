"""Adapt native receipts for exact committed cast quantities."""

import _quorune_rules_native as _native

from .public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec
from .query_effect_amount_model import PublicQueryAmountError
from .scalar_effect_amount_model import ScalarAmountOrigin, scalar_amount_specs, SCALAR_AMOUNT_CAPABILITY, SCALAR_AMOUNT_MECHANIC


CAST_MANA_VALUE_CAPABILITY = "quantity_expression.cast_spell_mana_value"
CAST_MANA_VALUE_MECHANIC = "cast-spell-mana-value-amount"
CAST_LOCKED_AMOUNT_FIELD = _native.CAST_LOCKED_AMOUNT_FIELD
CAST_LOCKED_COPY_FIELD = _native.CAST_LOCKED_COPY_FIELD
CAST_LOCKED_RESULT_FIELD = _native.CAST_LOCKED_RESULT_FIELD
CAST_LOCKED_TEMPLATE = _native.CAST_LOCKED_TEMPLATE
CAST_LOCKED_MECHANICS = ("cr-121-drawing-a-card", "cr-119-life")


def _mana_dependencies(effects, mechanics, event, *, runtime):
    return _native.cast_mana_value_dependencies_native(
        effects, mechanics, event, runtime, scalar_amount_specs, ScalarAmountOrigin.CAST_SPELL_MANA_VALUE,
        SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC, SCALAR_AMOUNT_CAPABILITY, CAST_MANA_VALUE_CAPABILITY,
    )


def cast_mana_value_amount_dependencies(effects, mechanics):
    return _mana_dependencies(effects, mechanics, None, runtime=False)


def cast_mana_value_runtime_dependencies(program):
    return _mana_dependencies(program.effects, program.coverage, program.event, runtime=True)


def committed_cast_mana_value_facts(item):
    return _native.committed_cast_mana_value_native(item, PublicQueryAmountError)


def inherited_cast_locked_copy_fields(context):
    if CAST_LOCKED_AMOUNT_FIELD not in context and CAST_LOCKED_COPY_FIELD not in context:
        return {}
    return _native.cast_locked_copy_fields_native(context)


def _cast_locked_aggregate():
    return PublicCharacteristicAggregateSpec("power", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY)


def cast_locked_draw_life_effects(aggregate, multiplier):
    return _native.cast_locked_scoped_result_pair(aggregate, _cast_locked_aggregate(), multiplier)


def decode_cast_locked_result(effects):
    aggregate, multiplier = _native.decode_cast_locked_result_pair(effects)
    return PublicCharacteristicAggregateSpec.from_dict(aggregate), multiplier


def cast_locked_node_dependencies(*, effects, target_schema, mechanic_ids):
    from .resolution_conditions import PUBLIC_SELF_REPLACEMENT_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY

    base = (PUBLIC_SELF_REPLACEMENT_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY,
            "zone.draw.library_to_hand", "life.change.effect")
    try:
        return _native.cast_locked_node_dependencies_native(
            effects, target_schema, mechanic_ids, PublicCharacteristicAggregateSpec.from_dict,
            _cast_locked_aggregate, base, *CAST_LOCKED_MECHANICS,
        ) or ()
    except (TypeError, ValueError, KeyError):
        return ()
