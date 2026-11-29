"""Exact resolution results from the legal target creature's power."""

from collections.abc import Mapping

from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import thaw_value
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY,
    TARGET_CREATURE_POWER_CAPABILITY,
    TARGET_CREATURE_POWER_VERSION,
    ScalarAmountOrigin,
    ScalarEffectAmountSpec,
    scalar_amount_specs,
)


TARGET_POWER_HASTE_CAPABILITY = "continuous.resolution.target_power_haste_and_stats"
TARGET_POWER_HASTE_TEMPLATE = "target-current-power-haste-and-stats-v1"
_TARGET_POWER_HASTE_BINDING = "scalar:x:target-power-haste"


def target_power_haste_schema():
    from ..compiler.direct_target import direct_permanent_target_spec

    return direct_permanent_target_spec("another target creature you control").to_target_schema()


def target_power_haste_effect(*, binding_id=_TARGET_POWER_HASTE_BINDING):
    from ..compiler.fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate

    amount = ScalarEffectAmountSpec(
        ScalarAmountOrigin.TARGET, characteristic="power", binding_id=binding_id,
    ).to_dict()
    template = FixedSourceCharacteristicsTemplate(source_kind="creature", keywords=("Haste",))
    return {**template.effects[0], "card": "$target.0", "power": amount, "toughness": dict(amount)}


def _matches_target_power_haste_binding(binding_id):
    return (type(binding_id) is str and (binding_id == _TARGET_POWER_HASTE_BINDING
            or binding_id.endswith(":" + _TARGET_POWER_HASTE_BINDING)))


def _target_power_haste_node_capabilities(effects, target_schema, cost_schema):
    if (cost_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping)
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or target_schema.get("source_exclusion") is not True
            or thaw_value(target_schema) != target_power_haste_schema()):
        return ()
    effect = effects[0]
    try:
        power = ScalarEffectAmountSpec.from_dict(effect.get("power"))
        toughness = ScalarEffectAmountSpec.from_dict(effect.get("toughness"))
    except (TypeError, ValueError):
        return ()
    declared = power.binding_id
    if (not _matches_target_power_haste_binding(declared) or declared != toughness.binding_id
            or thaw_value(effect) != target_power_haste_effect(binding_id=declared)):
        return ()
    from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES

    return (
        TARGET_POWER_HASTE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "target.revalidate_resolution", "trigger.placement.apnap",
        *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Haste"],
    )


def _uses_target_power_haste(effect):
    return (
        effect.get("op") == "apply_source_characteristics_until_end_of_turn"
        and effect.get("card") == "$target.0"
        and any(_matches_target_power_haste_binding(spec.binding_id)
                for spec in scalar_amount_specs(effect))
    )


def target_creature_power_effect(operation):
    amount = ScalarEffectAmountSpec(
        ScalarAmountOrigin.TARGET_CREATURE_POWER, characteristic="power", schema_version=TARGET_CREATURE_POWER_VERSION,
    ).to_dict()
    if operation == "draw":
        return {"op": "draw", "player": "$controller", "count": amount, "private": True}
    if operation == "life":
        return {"op": "life", "player": "$controller", "delta": amount}
    raise ValueError("Target creature power requires one ordinary draw or life gain")


def target_creature_power_node_capabilities(*, effects, target_schema, cost_schema=None):
    if required := _target_power_haste_node_capabilities(effects, target_schema, cost_schema):
        return required
    if (cost_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping)
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int):
        return ()
    from ..compiler.direct_target import direct_permanent_target_spec
    from ..compiler.optional_effect_templates import FIXED_OPTIONAL_EFFECT_CAPABILITY, OPTIONAL_EFFECT_OPERATION

    effect = effects[0]
    is_optional = effect.get("op") == OPTIONAL_EFFECT_OPERATION
    optional_capabilities = ()
    if is_optional:
        children = effect.get("effects")
        if (set(effect) != {"op", "player", "effects"} or effect["player"] != "$controller"
                or not isinstance(children, (tuple, list)) or len(children) != 1 or not isinstance(children[0], Mapping)):
            return ()
        effect = children[0]
        optional_capabilities = (FIXED_OPTIONAL_EFFECT_CAPABILITY,)
    operation = effect.get("op")
    if operation not in ("draw", "life"):
        return ()
    slot = "count" if operation == "draw" else "delta"
    amount = effect.get(slot)
    if (not isinstance(amount, Mapping) or amount.get("origin") != ScalarAmountOrigin.TARGET_CREATURE_POWER
            or effect != target_creature_power_effect(operation)):
        return ()
    if operation == "draw" and effect["private"] is not True:
        return ()
    try:
        ScalarEffectAmountSpec.from_dict(amount)
    except (TypeError, ValueError):
        return ()
    controlled = direct_permanent_target_spec("target creature you control").to_target_schema()
    any_creature = direct_permanent_target_spec("target creature").to_target_schema()
    if not (target_schema == controlled or operation == "life" and not is_optional and target_schema == any_creature):
        return ()
    if operation == "draw" and is_optional:
        return ()
    result = "zone.draw.library_to_hand" if operation == "draw" else "life.change.effect"
    return (TARGET_CREATURE_POWER_CAPABILITY, SCALAR_AMOUNT_CAPABILITY,
            "target.revalidate_resolution", result, *optional_capabilities)


def target_creature_power_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..counter_placement_sets import SOURCE_POWER_COMBAT_COUNTER_CONDITION
    from .effect_shape_walkers import nested_effects

    values = (program.effects, getattr(program, "handlers", ()))
    if (TARGET_POWER_HASTE_CAPABILITY in program.capability_dependencies
            or any(_uses_target_power_haste(effect) for effect in nested_effects(values))):
        required = _target_power_haste_node_capabilities(
            program.effects, program.target_schema, program.cost_schema,
        )
        if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
                or thaw_value(program.event_condition) != SOURCE_POWER_COMBAT_COUNTER_CONDITION
                or not program.ability_id.startswith("trigger:") or program.handlers
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.trigger_limit is not None):
            raise ValueError("Target power and haste require one other controlled creature at your beginning of combat")
        return required
    if not any(spec.origin is ScalarAmountOrigin.TARGET_CREATURE_POWER for spec in scalar_amount_specs(values)):
        return ()
    dependencies = target_creature_power_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, cost_schema=program.cost_schema,
    )
    if not dependencies or getattr(program, "handlers", ()):
        raise ValueError("Target creature power requires its exact creature target and one controller result")
    return dependencies
