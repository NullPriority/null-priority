"""Close represented instructions that read or update permanent designations."""

from collections.abc import Mapping

from ..native_rules import native
native_harness_price_kind = native.native_harness_price_kind

from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
from ..suspect_model import SUSPECT_CAPABILITY, SUSPECT_MECHANIC, SUSPECT_OPERATION
from ..permanent_designations import (
    HARNESS_CAPABILITY, HARNESS_OPERATION, INFINITY_SOURCE_FIELD, INFINITY_UPKEEP_CAPABILITY,
    INFINITY_END_STEP_BLINK_CAPABILITY, harness_effect,
)
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..replacement.immutable import thaw_value
from ..util import stable_json
from .rdup_5_common import is_closed_node_capabilities_program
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


def _reanimate_and_suspect_capabilities(effects, target_schema, mechanic_ids):
    from .reanimation_capability_shapes import fixed_target_reanimation_node_capabilities

    first, second = effects
    if not isinstance(first, Mapping) or not isinstance(second, Mapping):
        return ()
    if dict(second) != {"op": SUSPECT_OPERATION, "card": "$target.0"}:
        return ()
    if not isinstance(target_schema, Mapping):
        return ()
    if target_schema.get("types_any") != ["creature"] and "creature" not in target_schema.get("types_all", ()):
        return ()
    if type(target_schema.get("count")) is not int or target_schema["count"] != 1:
        return ()
    reanimate_mechanics = tuple(m for m in mechanic_ids if m != SUSPECT_MECHANIC)
    reanimate_caps = fixed_target_reanimation_node_capabilities(
        effects=(first,), target_schema=target_schema, mechanic_ids=reanimate_mechanics,
    )
    if not reanimate_caps:
        return ()
    try:
        suspect_caps = suspect_descriptor_dependencies(second)
    except (TypeError, ValueError):
        return ()
    return tuple(dict.fromkeys((*reanimate_caps, *suspect_caps)))


def suspect_node_capabilities(*, effects, target_schema, mechanic_ids):
    if SUSPECT_MECHANIC not in mechanic_ids:
        return ()
    if len(effects) == 2:
        return _reanimate_and_suspect_capabilities(effects, target_schema, mechanic_ids)
    if len(effects) != 1:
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
    return is_closed_node_capabilities_program(suspect_node_capabilities, program)


def harness_activation_capabilities(effects, target_schema, active_zone, cost_schema):
    from dataclasses import replace
    from ..activation_cost_choice import CostChoice
    from ..additional_cost_vocabulary import EXILE_ONE_FROM_BATTLEFIELD_COST
    from ..sacrifice_union_model import controlled_permanent_predicate

    predicate = replace(controlled_permanent_predicate(), types_all=("creature",))
    choice = CostChoice(EXILE_ONE_FROM_BATTLEFIELD_COST, count=1, zone="battlefield", predicate=predicate.to_dict())
    if (not isinstance(cost_schema, Mapping) or active_zone != "battlefield" or target_schema is not None
            or thaw_value(effects) != [harness_effect()]):
        return ()
    price = {key: thaw_value(value) for key, value in cost_schema.items() if key != "text"}
    kind = native_harness_price_kind(price, stable_json(price.get("choices")), stable_json([choice.compact()]))
    if kind == "mana_tap":
        return (HARNESS_CAPABILITY, "activation.tap_untap_cost.haste")
    if kind == "mana_tap_exile_creature":
        return (HARNESS_CAPABILITY, "activation.selected_zone_change.fixed", "zone.change.destination_replacement")
    return ()


def _infinity_schedule_condition(step):
    return {"all": [
        {"field": "step", "op": "eq", "value": step},
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": INFINITY_SOURCE_FIELD, "op": "truthy", "value": True},
    ]}


def infinity_upkeep_condition():
    return _infinity_schedule_condition("upkeep")


def infinity_end_step_condition():
    return _infinity_schedule_condition("end_step")


def infinity_end_step_blink_capabilities(effects, target_schema):
    from ..linked_exile_return_model import LinkedExileReturnSpec
    from .linked_exile_return_shapes import linked_exile_return_node_capabilities

    target = {"zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"],
              "controller_relation": "you", "source_exclusion": True, "up_to": 1}
    if stable_json(thaw_value(target_schema)) != stable_json(target) or len(effects) != 2:
        return ()
    expected = LinkedExileReturnSpec(timing="immediate", controller="owner").to_dict()
    if any(stable_json(thaw_value(effect.get("spec"))) != stable_json(expected) for effect in effects):
        return ()
    required = linked_exile_return_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=("linked-exile-return", "cr-115-targets"),
    )
    if not required:
        return ()
    return (*required, INFINITY_END_STEP_BLINK_CAPABILITY, "trigger.effect.fixed_event",
            "trigger.placement.apnap", "target.revalidate_resolution")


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

    declared = set(program.capability_dependencies)
    infinity = {INFINITY_UPKEEP_CAPABILITY, INFINITY_END_STEP_BLINK_CAPABILITY}
    if _mentions_infinity(program.event_condition) or infinity & declared:
        condition = stable_json(thaw_value(program.event_condition))
        if condition == stable_json(infinity_upkeep_condition()):
            variant = INFINITY_UPKEEP_CAPABILITY
            required = infinity_upkeep_reanimation_capabilities(program.effects, program.target_schema)
        elif condition == stable_json(infinity_end_step_condition()):
            variant = INFINITY_END_STEP_BLINK_CAPABILITY
            required = infinity_end_step_blink_capabilities(program.effects, program.target_schema)
        else:
            raise ValueError("Infinity requires its exact original harnessed step")
        if (not required or program.event != "step.begin" or program.active_zone != "battlefield"
                or program.handlers or program.trigger_limit is not None or program.cost_schema is not None
                or (declared & infinity) - {variant}
                or FIXED_PUBLIC_STATE_INTERVENING_COVERAGE in program.coverage):
            raise ValueError("Infinity requires the complete harnessed trigger and original target result")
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
