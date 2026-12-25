"""Adapt native receipts for exact committed cast quantities."""

from collections.abc import Mapping

from .native_rules import native as _native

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
COLORLESS_CAST_SOURCE_GROWTH_TEMPLATE = "colorless-cast-mana-value-source-growth-v1"


def _mana_dependencies(effects, mechanics, event, *, runtime):
    return _native.cast_mana_value_dependencies_native(
        effects, mechanics, event, runtime, scalar_amount_specs, ScalarAmountOrigin.CAST_SPELL_MANA_VALUE,
        SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC, SCALAR_AMOUNT_CAPABILITY, CAST_MANA_VALUE_CAPABILITY,
    )


def cast_mana_value_amount_dependencies(effects, mechanics):
    return _mana_dependencies(effects, mechanics, None, runtime=False)


def colorless_cast_source_growth_effect():
    from .scalar_effect_amount_model import ScalarEffectAmountSpec

    amount = ScalarEffectAmountSpec(
        ScalarAmountOrigin.CAST_SPELL_MANA_VALUE, characteristic="mana_value", schema_version=8,
    ).to_dict()
    return {
        "op": "apply_source_characteristics_until_end_of_turn", "card": "$source.zone_object",
        "set_card_types": None, "set_subtypes": None, "set_colors": None,
        "base_power": None, "base_toughness": None, "power": amount, "toughness": amount,
        "keywords": ["Trample"],
    }


def is_colorless_cast_source_growth_effect(effect):
    from .replacement.immutable import FrozenMap

    return (effect.get("op") == "apply_source_characteristics_until_end_of_turn"
            and isinstance(effect.get("power"), Mapping)
            and FrozenMap(effect) == FrozenMap(colorless_cast_source_growth_effect()))


def colorless_cast_source_growth_context(event, active_zone, condition):
    from .replacement.immutable import FrozenMap

    return (event, active_zone) == ("spell.cast", "battlefield") and FrozenMap(condition or {}) == FrozenMap({"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "colors", "op": "falsy", "value": True},
    ]})


def cast_mana_value_runtime_dependencies(program):
    required = _mana_dependencies(program.effects, program.coverage, program.event, runtime=True)
    if any(is_colorless_cast_source_growth_effect(effect) for effect in program.effects):
        from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if (len(program.effects) != 1 or program.target_schema is not None or program.cost_schema is not None
                or program.trigger_limit is not None or program.handlers
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or not colorless_cast_source_growth_context(program.event, program.active_zone, program.event_condition)):
            raise ValueError("Cast-based source growth needs its original controlled colorless cast")
    return required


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
