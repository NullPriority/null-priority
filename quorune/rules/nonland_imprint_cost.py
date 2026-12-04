"""Bind a nonland hand imprint to one shared-card-type casting discount."""

from collections.abc import Mapping

from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierV2Spec
from ..linked_exile_return_model import validate_linked_ability_binding
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


CHOICE = "choose_linked_nonland_imprint"
PAIR = "linked_nonland_imprint_pair"
COST_HANDLER = "cast.cost.linked-nonland-imprint-types.v1"
CAPABILITY = "casting.cost.modifier.linked_nonland_imprint_types"
REQUIREMENTS = (
    CAPABILITY, "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
    "trigger.event.normalized_zone_change", "casting.cost.modifier.fixed_query",
)


def nonland_imprint_eligible(types, *, physical):
    return physical and "land" not in types


def nonland_imprint_effect(pair, *, actor="$controller"):
    validate_linked_ability_binding(pair)
    return {"op": CHOICE, "schema_version": 1, "player": actor, PAIR: pair}


def nonland_imprint_pair(effect, *, actor="$controller"):
    if not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int:
        raise ValueError("An optional nonland imprint requires its exact version")
    pair = effect.get(PAIR)
    if FrozenMap(effect) != FrozenMap(nonland_imprint_effect(pair, actor=actor)):
        raise ValueError("An optional nonland imprint changed its controller or ability pair")
    return pair


def nonland_imprint_modifier():
    return PublicCastCostModifierV2Spec(
        affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
        predicates_any=(ObjectQuerySpec(),),
        mana_adjustment=(("GENERIC", -2),),
    )


def nonland_imprint_cost_descriptor(pair):
    validate_linked_ability_binding(pair)
    return {"handler_id": COST_HANDLER, "schema_version": 1, "event": "cast.cost.modify",
            PAIR: pair, "modifier": nonland_imprint_modifier().to_dict()}


def nonland_imprint_cost_pair(descriptor):
    if not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int:
        raise ValueError("A nonland imprint discount requires its exact version")
    pair = descriptor.get(PAIR)
    if FrozenMap(descriptor) != FrozenMap(nonland_imprint_cost_descriptor(pair)):
        raise ValueError("A nonland imprint discount requires one fixed reduction for its own caster")
    return pair


def nonland_imprint_cost_program_dependencies(program):
    choices = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                    if effect.get("op") == CHOICE)
    readers = tuple(handler for handler in program.handlers if handler.get("handler_id") == COST_HANDLER)
    if not choices and not readers and CAPABILITY not in program.capability_dependencies:
        return ()
    if (program.active_zone != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None):
        raise ValueError("The nonland imprint requires its original untargeted battlefield pair")
    if (program.event == "permanent.enter.self" and len(choices) == 1
            and tuple(program.effects) == choices and not program.handlers):
        nonland_imprint_pair(choices[0])
        return REQUIREMENTS
    if (program.event == "cast.cost.modify" and len(readers) == 1
            and tuple(program.handlers) == readers and not program.effects and not choices):
        nonland_imprint_cost_pair(readers[0])
        return REQUIREMENTS
    raise ValueError("The nonland imprint needs one exact original producer or consumer")


def is_closed_nonland_imprint_cost_program(program):
    try:
        required = nonland_imprint_cost_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def validate_nonland_imprint_cost_group(abilities):
    producers = []
    consumers = []
    for program in abilities:
        if not nonland_imprint_cost_program_dependencies(program):
            continue
        face = program.provenance.get("face_id") or "front"
        if program.event == "permanent.enter.self":
            producers.append((face, nonland_imprint_pair(program.effects[0])))
        else:
            consumers.append((face, nonland_imprint_cost_pair(program.handlers[0])))
    if (producers or consumers) and (len(producers) != 1 or producers != consumers):
        raise ValueError("A nonland imprint discount requires its one matching same-face producer")
