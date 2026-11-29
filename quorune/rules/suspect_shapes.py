"""Close represented instructions that read or update permanent designations."""

from collections.abc import Mapping

from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
from ..suspect_model import SUSPECT_CAPABILITY, SUSPECT_MECHANIC, SUSPECT_OPERATION
from ..permanent_designations import (
    HARNESS_CAPABILITY, HARNESS_OPERATION, INFINITY_SOURCE_FIELD, INFINITY_UPKEEP_CAPABILITY,
    harness_effect,
)
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..replacement.immutable import thaw_value
from ..util import stable_json
from .permanent_predicate_capability_shapes import (
    direct_permanent_target_schema_is_closed, direct_target_predicate_capabilities,
)

_ENCHANTED = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "creature").to_dict()
_TARGET_REFS = ("$target.0", "$target_group.target_0.0", "$target_group.target_1.0")
_TARGET_LISTS = ("$targets", *(f"$target_group.clause_{index}" for index in range(4)))


def designation_descriptor_dependencies(effect):
    if isinstance(effect, Mapping) and effect.get("op") == HARNESS_OPERATION:
        if dict(effect) != harness_effect():
            raise ValueError("Harness requires its exact original source operand")
        return (HARNESS_CAPABILITY,)
    return suspect_descriptor_dependencies(effect)


def suspect_descriptor_dependencies(effect):
    if not isinstance(effect, Mapping) or effect.get("op") != SUSPECT_OPERATION:
        return ()
    if dict(effect) == {"op": SUSPECT_OPERATION, "clear": "suspected_creatures"}:
        return (SUSPECT_CAPABILITY,)
    if set(effect) == {"op", "card"}:
        ref = effect["card"]
        if ref == "$source.zone_object" or ref == _ENCHANTED:
            return (SUSPECT_CAPABILITY,)
        if ref in _TARGET_REFS:
            return (SUSPECT_CAPABILITY, "target.revalidate_resolution")
    if set(effect) == {"op", "cards"} and effect["cards"] in _TARGET_LISTS:
        return (SUSPECT_CAPABILITY, "target.revalidate_resolution")
    raise ValueError("Suspect requires a represented creature target, source or attached reference")


def suspect_node_capabilities(*, effects, target_schema, mechanic_ids):
    if SUSPECT_MECHANIC not in mechanic_ids or len(effects) != 1:
        return ()
    effect = effects[0]
    try:
        required = suspect_descriptor_dependencies(effect)
    except (TypeError, ValueError):
        return ()
    if not required:
        return ()
    optional_targets = effect.get("cards") == "$targets"
    if effect.get("card") != "$target.0" and not optional_targets:
        return required if target_schema is None and "target.revalidate_resolution" not in required else ()
    if "cr-115-targets" not in mechanic_ids or not isinstance(target_schema, Mapping):
        return ()
    schema = dict(target_schema)
    if optional_targets and "up_to" not in schema:
        return ()
    if "up_to" in schema:
        optional = schema.pop("up_to")
        if type(optional) is not int or optional != 1 or "count" in schema:
            return ()
        schema["count"] = 1
    if not direct_permanent_target_schema_is_closed(schema) or (
        schema.get("types_any") != ["creature"] and "creature" not in schema.get("types_all", ())
    ):
        return ()
    return (*required, *direct_target_predicate_capabilities(schema))


def is_closed_suspect_program(program):
    required = suspect_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(required) and set(required).issubset(program.capability_dependencies)


def harness_activation_capabilities(effects, target_schema, active_zone, cost_schema):
    from dataclasses import replace
    from ..activation_cost_choice import CostChoice
    from ..additional_cost_vocabulary import EXILE_ONE_FROM_BATTLEFIELD_COST
    from ..sacrifice_union_model import controlled_permanent_predicate

    predicate = replace(controlled_permanent_predicate(), types_all=("creature",))
    choice = CostChoice(EXILE_ONE_FROM_BATTLEFIELD_COST, count=1, zone="battlefield", predicate=predicate.to_dict())
    price = {
        "mana": {**dict.fromkeys("WUBRGC", 0), "B": 1, "GENERIC": 6},
        "tap_source": True, "untap_source": False, "discard_source": False,
        "sacrifice_source": False, "exile_source": False, "life_payment": 0, "energy_payment": 0,
        "loyalty_delta": None, "source_counter_removal_cost": None,
        "complex_symbols": [], "choices": [choice.compact()], "uncompiled_costs": [],
    }
    if not isinstance(cost_schema, Mapping):
        return ()
    typed_price = {key: thaw_value(value) for key, value in cost_schema.items() if key != "text"}
    if (active_zone != "battlefield" or target_schema is not None
            or stable_json(typed_price) != stable_json(price)
            or thaw_value(effects) != [harness_effect()]):
        return ()
    return (HARNESS_CAPABILITY, "activation.selected_zone_change.fixed", "zone.change.destination_replacement")


def infinity_upkeep_condition():
    return {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": INFINITY_SOURCE_FIELD, "op": "truthy", "value": True},
    ]}


def infinity_upkeep_reanimation_capabilities(effects, target_schema):
    from .reanimation_capability_shapes import fixed_target_reanimation_node_capabilities

    expected = {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                "types_any": ["creature"], "count": 1}
    if thaw_value(target_schema) != expected or thaw_value(effects) != [
        {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False},
    ]:
        return ()
    move = fixed_target_reanimation_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=("fixed-target-reanimation", "cr-115-targets"),
    )
    if not move:
        return ()
    return (*move, INFINITY_UPKEEP_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
            "target.revalidate_resolution")


def _mentions_infinity(condition):
    if isinstance(condition, Mapping):
        return condition.get("field") == INFINITY_SOURCE_FIELD or any(
            _mentions_infinity(child) for child in condition.values()
        )
    return isinstance(condition, (list, tuple)) and any(_mentions_infinity(child) for child in condition)


def harness_infinity_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if _mentions_infinity(program.event_condition) or INFINITY_UPKEEP_CAPABILITY in program.capability_dependencies:
        required = infinity_upkeep_reanimation_capabilities(program.effects, program.target_schema)
        if (not required or program.event != "step.begin" or program.active_zone != "battlefield"
                or program.handlers or program.trigger_limit is not None or program.cost_schema is not None
                or stable_json(thaw_value(program.event_condition)) != stable_json(infinity_upkeep_condition())
                or FIXED_PUBLIC_STATE_INTERVENING_COVERAGE in program.coverage):
            raise ValueError("Infinity requires the complete harnessed own-upkeep trigger and original target result")
        return required
    if (HARNESS_CAPABILITY not in program.capability_dependencies
            and not any(effect.get("op") == HARNESS_OPERATION for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = harness_activation_capabilities(program.effects, program.target_schema, program.active_zone, program.cost_schema)
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1 or program.provenance.get("granted_only")):
        raise ValueError("Harness requires the complete original paid activation")
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("Harness requires one typed activation catalog")
    ability, = abilities
    if (ability.mana_ability or ability.sorcery_speed or ability.activation_limit is not None
            or ability.activation_conditions or ability.target_schema is not None or ability.zones != ("battlefield",)
            or ability.builtin_semantic_key != program.key
            or stable_json(activated_ability_cost(ability)) != stable_json(thaw_value(program.cost_schema))):
        raise ValueError("Harness lost its typed cost, timing or source authority")
    return required


def is_closed_permanent_designation_program(program):
    if is_closed_suspect_program(program):
        return True
    try:
        required = harness_infinity_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
