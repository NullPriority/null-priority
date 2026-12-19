from __future__ import annotations

"""Exact capability shape for the paired linked exile/return instruction."""

from typing import Any, Iterable, Mapping, Sequence

from ..linked_ability_exile_model import LINKED_ABILITY_EXILE_CAPABILITY
from ..linked_exile_return_model import (
    CONTROLLER_LIBRARY_TOP_HAND_BINDING, CONTROLLER_LIBRARY_TOP_HAND_CAPABILITY,
    CONTROLLER_LIBRARY_TOP_HAND_VERSION, controller_library_top_hand_effects,
    CONDITIONAL_EXILE_CAST_VERSION, CONDITIONAL_EXILE_CAST_BINDING, conditional_exile_cast_target_schema,
    CONDITIONAL_EXILE_CAPABILITY, LINKED_ABILITY_BINDING_PREFIX, LINKED_ABILITY_TIMING, LINKED_EXILE_RETURN_CAPABILITY,
    LINKED_EXILE_RETURN_MECHANIC, LINKED_EXILE_RETURN_OPERATION, LinkedExileReturnSpec, validate_linked_instruction,
    ANNOUNCED_OPPONENT_EXILE_CAPABILITY, LINKED_TRANSFORMED_RETURN_CAPABILITY,
    LINKED_FRONT_FACE_UP_RETURN_BINDING, LINKED_FRONT_FACE_UP_RETURN_VERSION,
    LINKED_BATCH_DEPARTURE_RETURN_CAPABILITY, LINKED_FADING_EXILE_CAPABILITY, LINKED_FADING_EXILE_VERSION,
    LINKED_FADING_HAND_BINDING, LinkedFadingScope, validate_linked_ability_binding,
    SAME_NAME_CONDITIONAL_EXILE_CAPABILITY, SAME_NAME_CONDITIONAL_EXILE_VERSION,
    LINKED_PUBLIC_ALL_CREATURES_END_STEP_VERSION, LINKED_PUBLIC_SET_END_STEP_VERSION,
    LINKED_PUBLIC_SET_NEXT_COMBAT_VERSION, LINKED_PUBLIC_SET_VERSIONS,
    SELECTED_CONDITIONAL_EXILE_VERSION, SelectedConditionalExileScope, conditional_exile_soldier_token,
    LINKED_TYPE_ENTRY_COUNTERS_VERSION, LINKED_TYPE_ENTRY_COUNTER_VERSIONS, LINKED_TYPE_ENTRY_COUNTERS_CAPABILITY,
    linked_type_entry_counter_target_schema,
    is_selected_conditional_exile, selected_conditional_exile_spec,
)
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..replacement.immutable import thaw_value
from ..target_cardinality import ANNOUNCED_TARGET_SET_CAPABILITY, AnnouncedTargetCardinality
from ..targets import TargetGroup
from .activation_counter_cost import SourceCounterRemovalCost
from .conditional_exile_cast import CAPABILITY as CONDITIONAL_EXILE_CAST_CAPABILITY


_LINKED_PAIR = (LINKED_EXILE_RETURN_CAPABILITY, LINKED_ABILITY_EXILE_CAPABILITY)
_FADING_PAIR = (*_LINKED_PAIR, LINKED_FADING_EXILE_CAPABILITY)
_OPPONENT_TARGET = {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1}
_FADE_COST = {
    "mana": dict.fromkeys(("B", "C", "G", "GENERIC", "R", "U", "W"), 0),
    "complex_symbols": [],
    "tap_source": False,
    "untap_source": False,
    "discard_source": False,
    "sacrifice_source": False,
    "exile_source": False,
    "life_payment": 0,
    "energy_payment": 0,
    "loyalty_delta": None,
    "source_counter_removal_cost": SourceCounterRemovalCost("fade", 1).to_dict(),
    "choices": [],
    "uncompiled_costs": [],
}


_SOURCE_EXILE_GLOBAL_CREATURE_COST = {
    "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 1},
    "complex_symbols": [],
    "tap_source": False,
    "untap_source": False,
    "discard_source": False,
    "sacrifice_source": False,
    "exile_source": True,
    "life_payment": 0,
    "energy_payment": 0,
    "loyalty_delta": None,
    "source_counter_removal_cost": None,
    "choices": [],
    "uncompiled_costs": [],
}


def uses_linked_fading_exile(effect):
    if LINKED_FADING_HAND_BINDING in effect:
        return True
    spec = effect.get("spec")
    return (effect.get("op") == LINKED_EXILE_RETURN_OPERATION and isinstance(spec, Mapping)
            and ("fading_scope" in spec or spec.get("schema_version") == LINKED_FADING_EXILE_VERSION))


def linked_fading_hand_payload_dependencies(effect, *, target_schema=_OPPONENT_TARGET):
    from .affected_player_discard_capability_shapes import fixed_affected_player_hand_exile_node_capabilities
    from ..compiler.affected_player_discard_templates import FIXED_AFFECTED_PLAYER_HAND_EXILE_MECHANIC

    if thaw_value(target_schema) != _OPPONENT_TARGET:
        return ()
    try:
        validate_linked_ability_binding(effect.get(LINKED_FADING_HAND_BINDING))
    except ValueError:
        return ()
    choice = {key: thaw_value(value) for key, value in effect.items() if key != LINKED_FADING_HAND_BINDING}
    if type(choice.get("count")) is not int or choice["count"] != 1 or choice.get("target") != "$target.0":
        return ()
    required = fixed_affected_player_hand_exile_node_capabilities(
        effects=(choice,), target_schema=_OPPONENT_TARGET,
        mechanic_ids=(FIXED_AFFECTED_PLAYER_HAND_EXILE_MECHANIC, "cr-402-hand", "cr-115-targets"),
    )
    if not required or set(required) != {
            "choice.affected_player.fixed_hand_exile", "target.revalidate_resolution",
            "zone.change.destination_replacement"}:
        return ()
    return (*required, *_FADING_PAIR)


def linked_ability_exile_node_capabilities(*, effects, target_schema, mechanic_ids):
    if LINKED_EXILE_RETURN_MECHANIC not in mechanic_ids or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping):
        return ()
    if LINKED_FADING_HAND_BINDING in effect:
        return (linked_fading_hand_payload_dependencies(effect, target_schema=target_schema)
                if "cr-115-targets" in mechanic_ids else ())
    if effect.get("op") != LINKED_EXILE_RETURN_OPERATION:
        return ()
    spec = effect.get("spec")
    if not isinstance(spec, Mapping) or spec.get("timing") != LINKED_ABILITY_TIMING:
        return ()
    if set(effect) != ({"op", "phase", "binding_id", "spec"} | ({"cards"} if effect.get("phase") == "exile" else set())):
        return ()
    try:
        validate_linked_instruction(effect)
    except (TypeError, ValueError):
        return ()
    typed = LinkedExileReturnSpec.from_dict(spec)
    if typed.fading_scope is not None:
        if effect["phase"] == "return":
            return _FADING_PAIR if target_schema is None else ()
        from ..compiler.direct_target import DirectPermanentTargetSpec

        if typed.fading_scope is LinkedFadingScope.OPPONENT_HAND or effect["cards"] != "$targets":
            return ()
        expected = DirectPermanentTargetSpec(types_any=(typed.fading_scope.value,)).to_target_schema()
        if thaw_value(target_schema) != expected or "cr-115-targets" not in mechanic_ids:
            return ()
        return (*_FADING_PAIR, "permanent.exile.effect", "target.revalidate_resolution")
    scope = typed.batch_departure_scope
    if scope is not None:
        from .linked_batch_departure_return import linked_batch_departure_target_schema

        batch = (*_LINKED_PAIR, LINKED_BATCH_DEPARTURE_RETURN_CAPABILITY)
        if effect["phase"] == "return":
            return batch if target_schema is None else ()
        expected = linked_batch_departure_target_schema(scope)
        if effect["cards"] != "$targets" or thaw_value(target_schema) != expected:
            return ()
        batch = (*batch, "permanent.exile.effect")
        if expected is not None:
            return (*batch, "target.revalidate_resolution") if "cr-115-targets" in mechanic_ids else ()
        return batch
    if effect["phase"] == "return":
        return _LINKED_PAIR if target_schema is None else ()
    if effect.get("cards") != "$targets":
        return ()
    from .node_capability_shapes import targeted_exile_node_capabilities
    if (isinstance(target_schema, Mapping) and type(target_schema.get("up_to")) is int
            and target_schema["up_to"] == 1 and {"count", "min", "max"}.isdisjoint(target_schema)):
        # The same linked exile carries zero or one announced target.
        target_schema = {key: value for key, value in target_schema.items() if key != "up_to"}
        target_schema["count"] = 1
    required = targeted_exile_node_capabilities(effects=({"op": "exile_permanent", "card": "$target.0"},),
        target_schema=target_schema, mechanic_ids=mechanic_ids)
    return (*required, *_LINKED_PAIR) if required else ()


def _uses_ability_link(value):
    if isinstance(value, Mapping):
        if uses_linked_fading_exile(value):
            return True
        spec = value.get("spec")
        binding = value.get("binding_id")
        if value.get("op") == LINKED_EXILE_RETURN_OPERATION and (
            isinstance(binding, str) and binding.startswith(LINKED_ABILITY_BINDING_PREFIX)
            or isinstance(spec, Mapping) and (spec.get("schema_version") == 3 or spec.get("timing") == LINKED_ABILITY_TIMING)
        ):
            return True
        return any(_uses_ability_link(child) for child in value.values())
    return isinstance(value, (list, tuple)) and any(_uses_ability_link(child) for child in value)


def same_name_conditional_exile_target_schema():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    return DirectPermanentTargetSpec(types_none=("land",), controller_relation="opponent").to_target_schema()


def announced_opponent_exile_target_schema():
    from ..target_cardinality import AnnouncedTargetCardinality

    schema = same_name_conditional_exile_target_schema()
    schema.pop("count")
    schema.update(distinct_controllers=True, retain_controller=True,
                  count_parameter=AnnouncedTargetCardinality(
                      selection="up_to", parameter="any_number", schema_version=2).to_dict())
    return schema


ANNOUNCED_NONSAGA_EXILE_CAPABILITY = "zone.exile_until_source_departure.announced_non_saga_player_set"


def announced_nonsaga_exile_target_schema():
    schema = announced_opponent_exile_target_schema()
    schema["controller_relation"] = "any"
    schema["subtypes_none"] = ["saga"]
    return schema


def _same_name_conditional_exile_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    specs = (effect.get("spec") for effect in nested_effects((program.effects, program.handlers))
             if effect.get("op") == LINKED_EXILE_RETURN_OPERATION)
    if not any(isinstance(spec, Mapping) and ("same_name_scope" in spec
               or spec.get("schema_version") == SAME_NAME_CONDITIONAL_EXILE_VERSION) for spec in specs):
        return ()
    required = linked_exile_return_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=(LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets"),
    )
    if (SAME_NAME_CONDITIONAL_EXILE_CAPABILITY not in required or program.event != "permanent.enter.self"
            or program.active_zone != "battlefield" or program.event_condition is not None
            or program.cost_schema is not None or program.handlers):
        raise ValueError("Same-name conditional exile requires the closed self-entry and source-departure pair")
    return required


def linked_fading_activation_capabilities(*, effects, target_schema, mechanic_ids, active_zone, cost_schema):
    required = linked_ability_exile_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
    )
    if LINKED_FADING_EXILE_CAPABILITY not in required or active_zone != "battlefield":
        return ()
    if not isinstance(cost_schema, Mapping):
        return ()
    cost = {key: thaw_value(value) for key, value in cost_schema.items() if key != "text"}
    printed_cost = cost_schema.get("text")
    if type(printed_cost) is not str or not printed_cost or cost != _FADE_COST:
        return ()
    return required


def _linked_fading_activation_runtime_dependencies(program, *, mechanics):
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = linked_fading_activation_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=mechanics, active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    abilities = activated_abilities_from_descriptors(program.handlers)
    if not required or len(program.handlers) != 1 or len(abilities) != 1:
        raise ValueError("A linked Fading activation requires its fixed named cost and activation catalog")
    ability, = abilities
    hand = LINKED_FADING_HAND_BINDING in program.effects[0]
    from ..compiler.activated_costs import activated_ability_cost

    if (ability.sorcery_speed is not hand or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.activation_conditions
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("A linked Fading activation has the wrong payment or timing")
    return required


def is_closed_linked_fading_activation_program(program):
    from .named_artifact_echo import CAPABILITY, program_dependencies

    if CAPABILITY in program.capability_dependencies:
        try:
            return bool(program_dependencies(program))
        except (TypeError, ValueError, KeyError):
            return False
    from .linked_creature_settlement import program_dependencies, uses_instruction

    if uses_instruction(program):
        try:
            return set(program_dependencies(program)).issubset(program.capability_dependencies)
        except (TypeError, ValueError, KeyError):
            return False
    from . import linked_death_upkeep

    if linked_death_upkeep.uses_instruction(program):
        try:
            return set(linked_death_upkeep.program_dependencies(program)).issubset(program.capability_dependencies)
        except (TypeError, ValueError, KeyError):
            return False
    if program.event != "activate" or not any(uses_linked_fading_exile(effect) for effect in program.effects):
        return False
    try:
        required = linked_ability_exile_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def _public_linked_set_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if not any(effect.get("op") == LINKED_EXILE_RETURN_OPERATION
               and isinstance(effect.get("spec"), Mapping)
               and effect["spec"].get("schema_version") in (*LINKED_PUBLIC_SET_VERSIONS, *LINKED_TYPE_ENTRY_COUNTER_VERSIONS)
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if len(program.effects) != 2:
        raise ValueError("Public linked set requires its exact two-phase ability")
    version = program.effects[0].get("spec", {}).get("schema_version")
    shell = (program.event, program.active_zone)
    if version == LINKED_PUBLIC_ALL_CREATURES_END_STEP_VERSION:
        from ..compiler.activated_costs import activated_ability_cost
        from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

        if (shell != ("activate", "battlefield") or program.event_condition is not None
                or not isinstance(program.cost_schema, Mapping) or len(program.handlers) != 1):
            raise ValueError("Global creature return requires its original source-exile activation")
        cost = {key: thaw_value(value) for key, value in program.cost_schema.items() if key != "text"}
        abilities = activated_abilities_from_descriptors(program.handlers)
        if cost != _SOURCE_EXILE_GLOBAL_CREATURE_COST or len(abilities) != 1:
            raise ValueError("Global creature return requires its exact paid original source")
        ability, = abilities
        if (ability.sorcery_speed or ability.mana_ability or ability.activation_conditions
                or ability.zones != ("battlefield",) or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
            raise ValueError("Global creature return requires the same offered payment and timing")
    elif version == LINKED_PUBLIC_SET_NEXT_COMBAT_VERSION:
        if shell != ("activate", "battlefield") or program.cost_schema is None:
            raise ValueError("Next-combat linked public exile requires its complete paid battlefield activation")
    elif (version not in {LINKED_PUBLIC_SET_END_STEP_VERSION, *LINKED_TYPE_ENTRY_COUNTER_VERSIONS}
          or shell != ("resolve", "stack") or program.handlers or not program.ability_id.startswith("spell:")):
        raise ValueError("Public linked end-step exile requires its exact resolving spell")
    if version in LINKED_TYPE_ENTRY_COUNTER_VERSIONS and (
        program.cost_schema is not None or program.event_condition is not None
    ):
        raise ValueError("Prospective entry counters require the complete original linked spell")
    required = linked_exile_return_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Public linked exile requires the exact set, timing and owner return")
    return required


def _selected_conditional_exile_capabilities(effects, target_schema, mechanics):
    if len(effects) != 1 or target_schema is not None or LINKED_EXILE_RETURN_MECHANIC not in mechanics:
        return ()
    try:
        scope = selected_conditional_exile_spec(effects[0]).selected_departure_scope
    except (TypeError, ValueError, KeyError):
        return ()
    depend = (LINKED_EXILE_RETURN_CAPABILITY, CONDITIONAL_EXILE_CAPABILITY, "attachment.aura.typed_restriction")
    if scope is SelectedConditionalExileScope.OTHER_NONLAND_PERMANENTS_WITH_SOLDIERS:
        from .committed_quantity_followups import fixed_followup_capabilities

        tokens = fixed_followup_capabilities(conditional_exile_soldier_token())
        return (*depend, *tokens) if tokens else ()
    return depend


def _has_selected_exile_instruction(value):
    if isinstance(value, Mapping):
        spec = value.get("spec")
        return (is_selected_conditional_exile(value)
                or (value.get("op") == LINKED_EXILE_RETURN_OPERATION and isinstance(spec, Mapping)
                    and spec.get("schema_version") == SELECTED_CONDITIONAL_EXILE_VERSION)
                or any(_has_selected_exile_instruction(child) for child in value.values()))
    return isinstance(value, (tuple, list)) and any(_has_selected_exile_instruction(child) for child in value)


def _conditional_cast_instruction(effect):
    spec = effect.get("spec")
    return (effect.get("op") == LINKED_EXILE_RETURN_OPERATION and isinstance(spec, Mapping)
            and spec.get("schema_version") == CONDITIONAL_EXILE_CAST_VERSION)


def owner_next_end_step_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "up_to": 1,
            "types_any": ["artifact", "creature"]}


def uses_owner_next_end_step_return(effect):
    from ..linked_exile_return_model import OWNER_NEXT_END_STEP_TIMING, OWNER_NEXT_END_STEP_VERSION

    spec = effect.get("spec")
    return isinstance(spec, Mapping) and (spec.get("schema_version") == OWNER_NEXT_END_STEP_VERSION
                                          or spec.get("timing") == OWNER_NEXT_END_STEP_TIMING)


def owner_next_end_step_activation_ok(active_zone, cost_schema):
    from .silver_exile_loyalty import _closed_loyalty_price

    return active_zone == "battlefield" and _closed_loyalty_price(cost_schema, 1)


def _owner_next_end_step_runtime_dependencies(program):
    from ..linked_exile_return_model import OWNER_NEXT_END_STEP_CAPABILITY
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    marked = any(uses_owner_next_end_step_return(effect) for effect in program.effects)
    if not marked and OWNER_NEXT_END_STEP_CAPABILITY not in getattr(program, "capability_dependencies", ()):
        return ()
    required = linked_exile_return_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or OWNER_NEXT_END_STEP_CAPABILITY not in required
            or program.event != "activate" or program.event_condition is not None or program.trigger_limit is not None
            or not owner_next_end_step_activation_ok(program.active_zone, program.cost_schema)
            or len(program.handlers) != 1):
        raise ValueError("The owner-timed linked return requires its exact positive loyalty activation")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("The owner-timed return lost its original loyalty action")
    ability, = abilities
    if (program.ability_id != f"ability:{ability.ability_id}" or ability.builtin_semantic_key != program.key
            or ability.zones != ("battlefield",) or ability.mana_ability or ability.activation_conditions
            or thaw_value(ability.target_schema) != owner_next_end_step_target_schema()
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("The owner-timed return lost its original cost or target authority")
    return (*required, "activation.loyalty.positive_counter_cost")


def linked_ability_exile_runtime_dependencies(program):
    if owner_return := _owner_next_end_step_runtime_dependencies(program):
        return owner_return
    from .named_artifact_echo import program_dependencies

    if named_echo := program_dependencies(program):
        return named_echo
    from .linked_creature_settlement import program_dependencies, uses_instruction

    if uses_instruction(program):
        return program_dependencies(program)
    from . import linked_death_upkeep

    if linked_death_upkeep.uses_instruction(program):
        return linked_death_upkeep.program_dependencies(program)
    if saga_return := _saga_front_face_return_runtime_dependencies(program):
        return saga_return
    from .effect_shape_walkers import nested_effects
    from .linked_return_subtype_counter import linked_subtype_counter_runtime_dependencies
    from .linked_exile_owner_tokens import linked_exile_owner_token_dependencies

    from .linked_return_subtype_draw import linked_subtype_draw_runtime_dependencies

    if required := linked_subtype_draw_runtime_dependencies(program):
        return required
    if required := linked_subtype_counter_runtime_dependencies(program):
        return required
    if required := linked_exile_owner_token_dependencies(program):
        return required
    if any(uses_controller_library_top_hand(effect) for effect in nested_effects((program.effects, program.handlers))):
        return _controller_library_top_hand_runtime_dependencies(program)
    from .linked_loyalty_exile_shapes import linked_loyalty_exile_runtime_dependencies

    if required := linked_loyalty_exile_runtime_dependencies(program):
        return required
    if any(effect.get("binding_id") == "blink:opponent-monarch"
           or (isinstance(effect.get("spec"), Mapping) and effect["spec"].get("timing") == "opponent_monarch")
           for effect in nested_effects((program.effects, program.handlers))):
        required = linked_exile_return_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not required or program.event != "permanent.enter.self" or program.active_zone != "battlefield"
                or program.event_condition is not None or program.cost_schema is not None or program.handlers):
            raise ValueError("Monarch exile requires the complete self-entry trigger")
        return required
    if any(_conditional_cast_instruction(effect) for effect in nested_effects((program.effects, program.handlers))):
        required = linked_exile_return_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not required or program.event != "permanent.enter.self" or program.active_zone != "battlefield"
                or program.event_condition is not None or program.cost_schema is not None or program.handlers):
            raise ValueError("Conditional exile casting requires its complete source-entry trigger")
        return required
    if _has_selected_exile_instruction(program.effects):
        required = _selected_conditional_exile_capabilities(program.effects, program.target_schema, program.coverage)
        if (not required or program.active_zone != "battlefield" or program.event != "permanent.enter.self"
                or program.event_condition is not None or program.cost_schema is not None or program.handlers):
            raise ValueError("Selected conditional exile requires its complete original source-entry trigger")
        return required
    if public_set := _public_linked_set_runtime_dependencies(program):
        return public_set
    if same_name := _same_name_conditional_exile_runtime_dependencies(program):
        return same_name
    if counter_end_step := counter_end_step_blink_runtime_dependencies(program):
        return counter_end_step
    if not _uses_ability_link(program.effects):
        return ()
    effects = program.effects
    mechanics = (LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets", "exile")
    if (len(effects) == 1 and effects[0].get("op") == "offer_optional_effect"
            and set(effects[0]) == {"op", "player", "effects"} and effects[0].get("player") == "$controller"
            and isinstance(effects[0]["effects"], (list, tuple))):
        effects = effects[0]["effects"]
        optional = ("effect.choice.optional_fixed",)
    else:
        optional = ()
    required = linked_ability_exile_node_capabilities(effects=effects, target_schema=program.target_schema, mechanic_ids=mechanics)
    if not required or program.active_zone != "battlefield" or program.event_condition is not None:
        raise ValueError("A linked ability requires one closed source-self instruction")
    if LINKED_FADING_EXILE_CAPABILITY in required:
        is_return = effects[0].get("phase") == "return"
        if optional or program.event != ("permanent.leave.self" if is_return else "activate"):
            raise ValueError("A linked Fading phase requires its matching source ability")
        if not is_return:
            return _linked_fading_activation_runtime_dependencies(program, mechanics=mechanics)
        if program.cost_schema is not None or program.handlers:
            raise ValueError("A linked Fading return requires the unwrapped source-departure trigger")
        return required
    phase = effects[0]["phase"]
    from ..linked_exile_return_model import is_linked_behold_hand_return_spec

    if is_linked_behold_hand_return_spec(effects[0]["spec"]) and (
        program.cost_schema is not None or program.handlers or program.trigger_limit is not None
    ):
        raise ValueError("Linked Behold requires an unqualified and unwrapped source departure")
    if LINKED_BATCH_DEPARTURE_RETURN_CAPABILITY in required and (optional or program.cost_schema is not None or program.handlers):
        raise ValueError("A linked batch requires its complete unwrapped source trigger")
    if (phase == "exile" and program.event != "permanent.enter.self"
            or phase == "return" and (program.event != "permanent.leave.self" or optional)):
        raise ValueError("The linked ability phase does not match its trigger")
    return (*required, *optional)


COUNTER_END_STEP_BLINK_CAPABILITY = "trigger.condition.source_counter_end_step_blink"
COUNTER_END_STEP_BLINK_BODY = (
    "exile up to one target creature you control, then return it to the battlefield under its owner's control."
)
_COUNTER_END_STEP_BLINK_CONTEXT = "linked_blink_source_counters"
_COUNTER_END_STEP_BLINK_MINIMUM = 4
_COUNTER_END_STEP_BLINK_COUNTER = "quest"


def counter_end_step_blink_condition():
    from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec

    return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
        amount=_COUNTER_END_STEP_BLINK_MINIMUM, counter_name=_COUNTER_END_STEP_BLINK_COUNTER)


def counter_end_step_blink_runtime_dependencies(program):
    declared = COUNTER_END_STEP_BLINK_CAPABILITY in program.capability_dependencies
    if not declared and (program.event != "step.begin" or not any(
        effect.get("op") == LINKED_EXILE_RETURN_OPERATION for effect in program.effects
    )):
        return ()
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    )
    from ..controller_creature_keyword_absence import is_controller_end_step_schedule

    condition = thaw_value(program.event_condition)
    parts = condition.get("all", ()) if isinstance(condition, Mapping) and set(condition) == {"all"} else ()
    predicate = {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
                 "condition": counter_end_step_blink_condition().to_dict()}
    if not declared and (len(parts) != 2 or parts[1] != predicate):
        return ()
    target = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
              "controller_relation": "you", "up_to": 1}
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or len(parts) != 2 or not is_controller_end_step_schedule(parts[0]) or parts[1] != predicate
            or parts[1]["value"] is not True or type(parts[1]["condition"].get("amount")) is not int
            or thaw_value(program.target_schema) != target or type(program.target_schema["up_to"]) is not int
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or FIXED_PUBLIC_STATE_INTERVENING_COVERAGE not in program.coverage or len(program.effects) != 2):
        raise ValueError("End-step blink requires its original source-counter predicate and optional creature target")
    spec = LinkedExileReturnSpec(timing="immediate").to_dict()
    if any(thaw_value(effect.get("spec")) != spec for effect in program.effects):
        raise ValueError("End-step blink requires immediate return under the owner's control")
    required = linked_exile_return_node_capabilities(effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=(LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets"))
    if not required:
        raise ValueError("End-step blink requires the paired linked exile and return")
    return (*required, "target.revalidate_resolution", "trigger.condition.fixed_public_state", COUNTER_END_STEP_BLINK_CAPABILITY)


def counter_end_step_blink_source_context(source, program):
    if COUNTER_END_STEP_BLINK_CAPABILITY not in program.capability_dependencies:
        return {}
    from .event_counter_threshold import initial_source_counter_observation

    return {
        "source_logical_object_id": source.logical_object_id,
        _COUNTER_END_STEP_BLINK_CONTEXT: initial_source_counter_observation(source, _COUNTER_END_STEP_BLINK_COUNTER),
    }


def _counter_end_step_blink_observation(context):
    from .event_counter_threshold import source_counter_observation

    return source_counter_observation(context, context_field=_COUNTER_END_STEP_BLINK_CONTEXT,
                                      counter=_COUNTER_END_STEP_BLINK_COUNTER)


def pin_counter_end_step_blink_departures(host, cards, *, error_type):
    from .event_counter_threshold import pin_counter_observation_departures

    pin_counter_observation_departures(host, cards, context_field=_COUNTER_END_STEP_BLINK_CONTEXT,
                                       read_observation=_counter_end_step_blink_observation, error_type=error_type)


def recheck_counter_end_step_blink(cards, context, *, controller, source_object_id):
    from .event_counter_threshold import current_or_departed_counter_count

    observation, subject = _counter_end_step_blink_observation(context)
    original_id = subject["logical_object_id"]
    original_controller = context.get("intervening_condition_controller")
    copy_from = context.get("copied_from_stack")
    if (context.get("event") != "step.begin" or context.get("step") != "end_step"
            or type(original_controller) is not str or context.get("player") != original_controller
            or (copy_from is None and controller != original_controller)
            or ("copied_from_stack" in context and (type(copy_from) is not str or not copy_from))
            or original_id != context.get("source_logical_object_id")
            or original_id.rpartition("@")[0] != source_object_id):
        raise ValueError("End-step blink lost its original source incarnation or scheduled occurrence")
    return current_or_departed_counter_count(cards, observation, subject) >= _COUNTER_END_STEP_BLINK_MINIMUM


def uses_controller_library_top_hand(effect: Mapping[str, Any]) -> bool:
    spec = effect.get("spec")
    return effect.get("op") == LINKED_EXILE_RETURN_OPERATION and (
        effect.get("binding_id") == CONTROLLER_LIBRARY_TOP_HAND_BINDING
        or isinstance(spec, Mapping) and spec.get("schema_version") == CONTROLLER_LIBRARY_TOP_HAND_VERSION
    )


def controller_library_top_hand_price_is_closed(cost_schema: Mapping[str, Any] | None) -> bool:
    if not isinstance(cost_schema, Mapping):
        return False
    cost = thaw_value(cost_schema)
    amount = cost.get("life_payment")
    text = cost.get("text")
    if type(amount) is not int or amount < 1 or type(text) is not str:
        return False
    expected = {
        "text": text, "life_payment": amount,
        "mana": dict.fromkeys(("B", "C", "G", "GENERIC", "R", "U", "W"), 0),
        "complex_symbols": [], "tap_source": False, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "energy_payment": 0, "loyalty_delta": None, "source_counter_removal_cost": None,
        "choices": [], "uncompiled_costs": [],
    }
    return (
        cost == expected
        and all(type(cost[key]) is type(value) for key, value in expected.items())
        and all(type(quantity) is int for quantity in cost["mana"].values())
    )


def controller_library_top_hand_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is not None or LINKED_EXILE_RETURN_MECHANIC not in mechanic_ids
            or thaw_value(effects) != list(controller_library_top_hand_effects())):
        return ()
    return (LINKED_EXILE_RETURN_CAPABILITY, CONTROLLER_LIBRARY_TOP_HAND_CAPABILITY)


def _controller_library_top_hand_runtime_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = controller_library_top_hand_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None
            or not controller_library_top_hand_price_is_closed(program.cost_schema)
            or len(program.handlers) != 1):
        raise ValueError("Private library exile requires its complete life-paid activation")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("Private library exile requires one typed activation")
    ability, = abilities
    if (ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Private library exile changed the paid activation or its timing")
    return required


def is_closed_controller_library_top_hand_program(program):
    if program.event != "activate" or not any(uses_controller_library_top_hand(effect) for effect in program.effects):
        return False
    try:
        required = _controller_library_top_hand_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return set(required).issubset(program.capability_dependencies)


OWNED_CREATURE_END_STEP_RETURN_CAPABILITY = "zone.linked_exile_return.owned_creature_end_step"


def owned_creature_end_step_return_target_schema():
    from ..compiler.direct_target import permanent_target_schema

    return {**permanent_target_schema(types_any=("creature",)), "source_exclusion": True, "owner_relation": "you"}


def is_owned_creature_end_step_return(spec, target_schema):
    return (thaw_value(target_schema) == owned_creature_end_step_return_target_schema()
            and spec == LinkedExileReturnSpec(timing="next_end_step", controller="actor", schema_version=1))


SAGA_OPPONENT_LAND_TAP_RETURN_CAPABILITY = "zone.linked_exile_return.saga_opponent_land_tap"
SAGA_GRAVEYARD_CREATURES_RETURN_CAPABILITY = "zone.linked_exile_return.saga_graveyard_creatures"
SAGA_BUDGETED_GRAVEYARD_RETURN_CAPABILITY = "zone.linked_exile_return.saga_budgeted_graveyard_creatures"
_SAGA_TAP_MECHANICS = ("tap-and-untap", "fixed-public-tap-state-set")
_SAGA_GRAVEYARD_RETURN_MECHANICS = ("fixed-public-zone-move", "fixed-public-zone-move-set")


def _saga_front_face_return_pair():
    linked = {
        "op": LINKED_EXILE_RETURN_OPERATION,
        "binding_id": LINKED_FRONT_FACE_UP_RETURN_BINDING,
        "spec": LinkedExileReturnSpec(
            controller="actor", schema_version=LINKED_FRONT_FACE_UP_RETURN_VERSION,
        ).to_dict(),
    }
    return ({**linked, "phase": "exile", "cards": "$source.zone_object"}, {**linked, "phase": "return"})


def saga_opponent_land_tap_return_effects():
    from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
    from ..object_predicate import ObjectQuerySpec

    lands = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
        controller_relation=PermanentControllerRelation.OPPONENTS,
    )
    return (
        {"op": "set_public_tap_state", "source": "$source", "set": lands.to_dict(), "tapped": True},
        *_saga_front_face_return_pair(),
    )


def saga_graveyard_creatures_return_effects():
    from ..object_predicate import ObjectQuerySpec
    from ..public_zone_moves import (
        PUBLIC_AURA_ENTRY_VERSION, PublicBattlefieldController, PublicZoneDestination, PublicZoneMoveSetSpec,
        PublicZoneOrigin, PublicZoneRelationAxis, PublicZoneSeatRelation,
    )

    cards = PublicZoneMoveSetSpec(
        query=ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False),
        origin=PublicZoneOrigin.GRAVEYARD, destination=PublicZoneDestination.BATTLEFIELD,
        relation_axis=PublicZoneRelationAxis.OWNER, seat_relation=PublicZoneSeatRelation.ANY,
        battlefield_controller=PublicBattlefieldController.ACTOR, schema_version=PUBLIC_AURA_ENTRY_VERSION,
    )
    return (
        {"op": "move_public_zone_set", "source": "$source", "set": cards.to_dict()},
        *_saga_front_face_return_pair(),
    )


def saga_budgeted_graveyard_creatures_return():
    from .graveyard_card_targets import PublicGraveyardCardTargetKind, PublicGraveyardCardTargetSpec
    from .rolled_graveyard_reanimation import RESULT_VERSION
    from ..target_cardinality import selected_target_count_descriptor

    schema = PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.CREATURE_CARD, "you").to_target_schema()
    schema.pop("count")
    schema.update(
        mana_value_total_max=6,
        mana_value_total_scope="own_graveyard",
        count_parameter=AnnouncedTargetCardinality("up_to", "any_number", 2).to_dict(),
    )
    reanimate = {
        "op": "reanimate_targets", "schema_version": RESULT_VERSION, "cards": "$targets",
        "maximum_targets": selected_target_count_descriptor(), "announced_target_count": True,
        "battlefield_controller": "actor", "battlefield_tapped": False,
    }
    return (reanimate, *_saga_front_face_return_pair()), schema


def saga_budgeted_graveyard_return_capabilities(effects, target_schema):
    from .rolled_graveyard_reanimation import TARGET_CAPABILITY
    from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY
    from ..replacement.immutable import FrozenMap

    expected_effects, expected_schema = saga_budgeted_graveyard_creatures_return()
    if (not isinstance(target_schema, Mapping)
            or type(target_schema.get("mana_value_total_max")) is not int
            or FrozenMap(target_schema) != FrozenMap(expected_schema)
            or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, expected_effects))):
        return ()
    pair = linked_exile_return_node_capabilities(effects=effects[1:], target_schema=None,
                                                 mechanic_ids=(LINKED_EXILE_RETURN_MECHANIC,))
    return (
        SAGA_BUDGETED_GRAVEYARD_RETURN_CAPABILITY, TARGET_CAPABILITY, ANY_NUMBER_TARGET_CAPABILITY,
        "target.revalidate_resolution", "resolution.effect.fixed_homogeneous_target_set",
        "zone.reanimate.fixed_target", "zone.reanimate.fixed_target_set", *pair,
    ) if pair else ()


def saga_graveyard_creatures_return_capabilities(effects, target_schema):
    from .public_zone_move_capability_shapes import fixed_public_zone_move_set_node_capabilities

    if target_schema is not None or thaw_value(effects) != list(saga_graveyard_creatures_return_effects()):
        return ()
    reanimate = fixed_public_zone_move_set_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=_SAGA_GRAVEYARD_RETURN_MECHANICS,
    )
    linked = linked_exile_return_node_capabilities(
        effects=effects[1:], target_schema=None, mechanic_ids=(LINKED_EXILE_RETURN_MECHANIC,),
    )
    return (SAGA_GRAVEYARD_CREATURES_RETURN_CAPABILITY, *reanimate, *linked) if reanimate and linked else ()


def saga_opponent_land_tap_return_capabilities(effects, target_schema):
    from .public_zone_move_capability_shapes import fixed_public_tap_state_set_node_capabilities

    if target_schema is not None or thaw_value(effects) != list(saga_opponent_land_tap_return_effects()):
        return ()
    tap = fixed_public_tap_state_set_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=_SAGA_TAP_MECHANICS,
    )
    linked = linked_exile_return_node_capabilities(
        effects=effects[1:], target_schema=None, mechanic_ids=(LINKED_EXILE_RETURN_MECHANIC,),
    )
    if not tap or not linked:
        return ()
    return (SAGA_OPPONENT_LAND_TAP_RETURN_CAPABILITY, *tap, *linked)


def _saga_front_face_return_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .effect_shape_walkers import nested_effects

    def uses_front_return(effect):
        spec = effect.get("spec")
        return (effect.get("binding_id") == LINKED_FRONT_FACE_UP_RETURN_BINDING or
                isinstance(spec, Mapping) and spec.get("schema_version") == LINKED_FRONT_FACE_UP_RETURN_VERSION)

    declared = set(program.capability_dependencies)
    if (not {SAGA_OPPONENT_LAND_TAP_RETURN_CAPABILITY, SAGA_GRAVEYARD_CREATURES_RETURN_CAPABILITY,
             SAGA_BUDGETED_GRAVEYARD_RETURN_CAPABILITY} & declared
            and not any(uses_front_return(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = (saga_opponent_land_tap_return_capabilities(program.effects, program.target_schema)
                or saga_graveyard_creatures_return_capabilities(program.effects, program.target_schema)
                or saga_budgeted_graveyard_return_capabilities(program.effects, program.target_schema))
    if (not required or (program.event, program.active_zone) != ("saga.chapter.3", "battlefield")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("An ordered linked front-face return requires a complete third Saga chapter")
    return required


def announced_artifact_creature_return_target_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact", "creature"],
        "count_parameter": AnnouncedTargetCardinality().to_dict(),
    }


def linked_exile_return_node_capabilities(*, effects: Sequence[Mapping[str, Any]], target_schema: Mapping[str, Any] | None, mechanic_ids: Iterable[str]) -> tuple[str, ...]:
    from .graveyard_exchange_model import (
        GRAVEYARD_EXCHANGE_CAPABILITY, GRAVEYARD_EXCHANGE_FIELD, is_exact_graveyard_exchange_sequence,
    )

    if any(GRAVEYARD_EXCHANGE_FIELD in effect for effect in effects):
        if (target_schema is None and LINKED_EXILE_RETURN_MECHANIC in mechanic_ids
                and is_exact_graveyard_exchange_sequence(effects)):
            return (GRAVEYARD_EXCHANGE_CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY,)
        return ()
    from .linked_return_subtype_counter import (
        linked_subtype_counter_node_capabilities, uses_linked_subtype_counter,
    )

    from .linked_return_subtype_draw import linked_subtype_draw_node_capabilities, uses_linked_subtype_draw

    if any(uses_linked_subtype_draw(effect) for effect in effects):
        return linked_subtype_draw_node_capabilities(effects, target_schema, mechanic_ids)
    if any(uses_linked_subtype_counter(effect) for effect in effects):
        return linked_subtype_counter_node_capabilities(effects, target_schema, mechanic_ids)
    if any(uses_controller_library_top_hand(effect) for effect in effects):
        return controller_library_top_hand_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if len(effects) == 1:
        if is_selected_conditional_exile(effects[0]):
            return _selected_conditional_exile_capabilities(effects, target_schema, mechanic_ids)
        return linked_ability_exile_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    mechanics = set(mechanic_ids)
    if len(effects) == 3:
        from ..ring_model import RING_MECHANIC, RING_TEMPTATION_CAPABILITY, RING_TEMPTATION_OPERATION

        expected_owned_creature = {
            "zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["creature"], "count": 1, "owner_relation": "you",
        }
        if (RING_MECHANIC in mechanics
                and thaw_value(target_schema) == expected_owned_creature
                and thaw_value(effects[0].get("spec")) == LinkedExileReturnSpec(timing="immediate", controller="actor").to_dict()
                and effects[2] == {"op": RING_TEMPTATION_OPERATION, "player": "$controller"}):
            pair = _linked_exile_pair_capabilities(effects[:2], target_schema, mechanics - {RING_MECHANIC})
            return (*pair, RING_TEMPTATION_CAPABILITY) if pair else ()
    return _linked_exile_pair_capabilities(effects, target_schema, mechanics)


def _linked_exile_pair_capabilities(effects, target_schema, mechanics):
    if LINKED_EXILE_RETURN_MECHANIC not in mechanics or len(effects) != 2:
        return ()
    first, second = effects
    if set(first) != {"op", "phase", "cards", "binding_id", "spec"} or set(second) != {"op", "phase", "binding_id", "spec"}:
        return ()
    if first.get("op") != LINKED_EXILE_RETURN_OPERATION or second.get("op") != LINKED_EXILE_RETURN_OPERATION or first.get("phase") != "exile" or second.get("phase") != "return" or first.get("spec") != second.get("spec") or first.get("binding_id") != second.get("binding_id"):
        return ()
    if type(first["binding_id"]) is not str or not first["binding_id"].startswith("blink:"):
        return ()
    try:
        spec = LinkedExileReturnSpec.from_dict(first["spec"])
        if spec.timing == "opponent_monarch":
            from ..compiler.monarch_exile import monarch_exile_pair

            _, pair, schema, expected = monarch_exile_pair()
            if schema.get("count") != 1:
                return ()
            if (tuple(thaw_value(e) for e in effects) != pair or thaw_value(target_schema) != schema
                    or type(target_schema.get("count")) is not int or not set(expected) <= mechanics):
                return ()
            return (LINKED_EXILE_RETURN_CAPABILITY, "variant.monarch.designate",
                    "target.revalidate_resolution", "zone.change.destination_replacement")
        if uses_owner_next_end_step_return(first):
            from ..linked_exile_return_model import OWNER_NEXT_END_STEP_CAPABILITY

            if (first["cards"] != "$targets" or thaw_value(target_schema) != owner_next_end_step_target_schema()
                    or type(target_schema.get("up_to")) is not int or "cr-115-targets" not in mechanics):
                return ()
            return (LINKED_EXILE_RETURN_CAPABILITY, OWNER_NEXT_END_STEP_CAPABILITY,
                    "target.revalidate_resolution", "zone.change.destination_replacement")
        if spec.front_face_up and (target_schema is not None or first["cards"] != "$source.zone_object"
                or first["binding_id"] != LINKED_FRONT_FACE_UP_RETURN_BINDING):
            return ()
        if spec.schema_version == CONDITIONAL_EXILE_CAST_VERSION:
            if (first["cards"] != "$targets" or first["binding_id"] != CONDITIONAL_EXILE_CAST_BINDING
                    or thaw_value(target_schema) != conditional_exile_cast_target_schema()
                    or "cr-115-targets" not in mechanics):
                return ()
            return (
                LINKED_EXILE_RETURN_CAPABILITY, CONDITIONAL_EXILE_CAPABILITY,
                "target.revalidate_resolution", CONDITIONAL_EXILE_CAST_CAPABILITY,
            )
        if spec.selected_departure_scope is not None:
            return ()
        if spec.schema_version in LINKED_TYPE_ENTRY_COUNTER_VERSIONS:
            from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY

            if (first["cards"] != "$targets"
                    or thaw_value(target_schema) != linked_type_entry_counter_target_schema(spec.schema_version)
                    or "cr-115-targets" not in mechanics):
                return ()
            cardinality = (ANY_NUMBER_TARGET_CAPABILITY,) if spec.schema_version == LINKED_TYPE_ENTRY_COUNTERS_VERSION else ()
            return (
                LINKED_EXILE_RETURN_CAPABILITY, LINKED_TYPE_ENTRY_COUNTERS_CAPABILITY,
                *cardinality, "target.revalidate_resolution",
                "counter.producer.effect_entry", "counter.placement.quantity_replacement",
            )
        if spec.public_set_scope is not None:
            scope = spec.public_set_scope
            expected = scope.target_schema()
            if (first["cards"] != scope.player_reference or thaw_value(target_schema) != expected
                    or (expected is not None and "cr-115-targets" not in mechanics)):
                return ()
            haste = (
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Haste"],
            ) if spec.schema_version == LINKED_PUBLIC_SET_NEXT_COMBAT_VERSION else ()
            activated = (
                ("activation.source_zone_change.fixed",)
                if spec.schema_version == LINKED_PUBLIC_ALL_CREATURES_END_STEP_VERSION else ()
            )
            return (LINKED_EXILE_RETURN_CAPABILITY, *(("target.revalidate_resolution",) if expected else ()), *haste, *activated)
        if thaw_value(target_schema) == announced_nonsaga_exile_target_schema():
            from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY

            if (first["cards"] != "$targets" or "cr-115-targets" not in mechanics
                    or spec != LinkedExileReturnSpec(timing="source_departure", schema_version=2)):
                return ()
            return (
                LINKED_EXILE_RETURN_CAPABILITY, CONDITIONAL_EXILE_CAPABILITY, ANNOUNCED_NONSAGA_EXILE_CAPABILITY,
                ANY_NUMBER_TARGET_CAPABILITY, "target.set.one_per_player", "target.revalidate_resolution",
            )
        if spec.announced_opponents:
            if (first["cards"] != "$targets" or thaw_value(target_schema) != announced_opponent_exile_target_schema()
                    or "cr-115-targets" not in mechanics):
                return ()
            from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY

            return (LINKED_EXILE_RETURN_CAPABILITY, CONDITIONAL_EXILE_CAPABILITY, ANNOUNCED_OPPONENT_EXILE_CAPABILITY,
                    ANY_NUMBER_TARGET_CAPABILITY, "target.set.one_per_player", "target.revalidate_resolution")
        if spec.same_name_scope is not None:
            if (first["cards"] != "$targets" or thaw_value(target_schema) != same_name_conditional_exile_target_schema()
                    or "cr-115-targets" not in mechanics):
                return ()
            return (LINKED_EXILE_RETURN_CAPABILITY, CONDITIONAL_EXILE_CAPABILITY,
                    SAME_NAME_CONDITIONAL_EXILE_CAPABILITY, "target.revalidate_resolution")
        if target_schema is None:
            if first["cards"] == "$event.permanent_object":
                if spec not in (
                    LinkedExileReturnSpec(timing="immediate", schema_version=1),
                    LinkedExileReturnSpec(timing="source_departure", schema_version=2),
                ):
                    return ()
            elif first["cards"] != "$source.zone_object":
                return ()
        else:
            if spec.transformed:
                return ()
            if "count_parameter" in target_schema:
                if (thaw_value(target_schema) != announced_artifact_creature_return_target_schema()
                        or first["cards"] != "$targets" or "cr-115-targets" not in mechanics
                        or spec != LinkedExileReturnSpec(timing="next_end_step")):
                    return ()
                return (LINKED_EXILE_RETURN_CAPABILITY, ANNOUNCED_TARGET_SET_CAPABILITY,
                        "target.revalidate_resolution")
            group = TargetGroup.from_mapping(target_schema)
            if first["cards"] != "$targets" or group.zones != ("battlefield",) or group.categories != ("permanent",) or group.max_targets not in {1, 2, 3, 4, 5, 6, 999} or group.min_targets not in {0, group.max_targets}:
                return ()
            if group.owner_relation != "any":
                if "cr-115-targets" not in mechanics:
                    return ()
                if is_owned_creature_end_step_return(spec, target_schema):
                    return (LINKED_EXILE_RETURN_CAPABILITY, OWNED_CREATURE_END_STEP_RETURN_CAPABILITY,
                            "target.revalidate_resolution")
                expected = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                            "source_exclusion": True, "owner_relation": "you"}
                expected_owned_creature = {
                    "zones": ["battlefield"], "categories": ["permanent"],
                    "types_any": ["creature"], "count": 1, "owner_relation": "you",
                }
                if (thaw_value(target_schema) not in (expected, expected_owned_creature)
                        or spec != LinkedExileReturnSpec(timing="immediate", controller="actor")):
                    return ()
                return (LINKED_EXILE_RETURN_CAPABILITY, "target.revalidate_resolution")
    except (TypeError, ValueError):
        return ()
    return tuple(sorted({LINKED_EXILE_RETURN_CAPABILITY,
        *((LINKED_TRANSFORMED_RETURN_CAPABILITY,) if spec.transformed else ()),
        *((CONDITIONAL_EXILE_CAPABILITY,) if spec.timing=='source_departure' else ()),
        *(capability for keyword in spec.keywords for capability in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword])}))
