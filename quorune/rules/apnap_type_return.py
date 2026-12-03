"""Closed APNAP type selection whose result is one owner-controlled return batch."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects

TYPE_RETURN_FIELD = "apnap_creature_type_return"
TYPE_RETURN_CAPABILITY = "zone.graveyard.return_apnap_chosen_type_union"
TYPE_RETURN_MECHANIC = "apnap-chosen-creature-type-return"
APNAP_OWN_CREATURE_RETURN_FIELD = "apnap_own_creature_return_version"
APNAP_OWN_CREATURE_RETURN_STATE = "_apnap_own_creature_return"
APNAP_OWN_CREATURE_RETURN_CAPABILITY = "zone.reanimate.apnap_owned_creature_choice"
APNAP_OWN_CREATURE_RETURN_MECHANIC = "fixed-public-zone-move"
_APNAP_OWN_CREATURE_RETURN_DEPENDENCIES = (
    APNAP_OWN_CREATURE_RETURN_CAPABILITY, "zone.move.fixed_public_set",
    "trigger.placement.apnap", "zone.change.destination_replacement",
)


def apnap_own_creature_return_effect():
    return {"op": "choose_option", APNAP_OWN_CREATURE_RETURN_FIELD: 1}


def type_return_effect():
    return {"op": "choose_creature_type", TYPE_RETURN_FIELD: 1}


def type_return_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is None and APNAP_OWN_CREATURE_RETURN_MECHANIC in mechanic_ids
            and len(effects) == 1 and type(effects[0].get(APNAP_OWN_CREATURE_RETURN_FIELD)) is int
            and FrozenMap(effects[0]) == FrozenMap(apnap_own_creature_return_effect())):
        return _APNAP_OWN_CREATURE_RETURN_DEPENDENCIES
    if (target_schema is None and TYPE_RETURN_MECHANIC in mechanic_ids and len(effects) == 1
            and type(effects[0].get(TYPE_RETURN_FIELD)) is int and FrozenMap(effects[0]) == FrozenMap(type_return_effect())):
        return (TYPE_RETURN_CAPABILITY, "trigger.placement.apnap", "zone.change.destination_replacement")
    return ()


def type_return_program_dependencies(program):
    from ..resolution_characteristic_model import (
        CHOSEN_CREATURE_TYPE_RESULT_FIELD, ChosenCreatureTypeResult,
    )

    nested = tuple(nested_effects((program.effects, program.handlers)))
    own = ChosenCreatureTypeResult.OWN_GRAVEYARD_CREATURE_RETURN
    own_descriptor = own.choice_effect()
    own_marked = tuple(
        effect for effect in nested
        if isinstance(effect.get(CHOSEN_CREATURE_TYPE_RESULT_FIELD), Mapping)
        and effect[CHOSEN_CREATURE_TYPE_RESULT_FIELD].get("result") == own.value
    )
    if own_marked:
        if (len(own_marked) != 1 or tuple(map(FrozenMap, program.effects)) != (FrozenMap(own_descriptor),)
                or (program.event, program.active_zone) != ("resolve", "stack")
                or program.target_schema is not None or program.handlers
                or program.cost_schema is not None or program.event_condition is not None):
            raise ValueError("The owned type return requires its original untargeted spell")
        return own.capability_dependencies
    own_choices = tuple(effect for effect in nested if APNAP_OWN_CREATURE_RETURN_FIELD in effect)
    if own_choices or APNAP_OWN_CREATURE_RETURN_CAPABILITY in program.capability_dependencies:
        required = type_return_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                                 mechanic_ids=program.coverage)
        if (APNAP_OWN_CREATURE_RETURN_CAPABILITY not in required or own_choices != tuple(program.effects)
                or (program.event, program.active_zone) != ("resolve", "stack")
                or program.handlers or program.cost_schema is not None or program.event_condition is not None):
            raise ValueError("APNAP creature return requires its original untargeted resolving spell")
        return required
    marked = tuple(effect for effect in nested if TYPE_RETURN_FIELD in effect)
    if not marked and TYPE_RETURN_CAPABILITY not in program.capability_dependencies:
        return ()
    required = type_return_node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or len(marked) != 1 or program.handlers or program.cost_schema is not None or program.event_condition is not None):
        raise ValueError("The type union requires its original untargeted spell")
    return required


def is_closed_type_return_program(program):
    if not {TYPE_RETURN_CAPABILITY, APNAP_OWN_CREATURE_RETURN_CAPABILITY}.intersection(program.capability_dependencies):
        return False
    try:
        required = type_return_program_dependencies(program)
    except ValueError:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind_type_return(host, item, effect):
    own_creatures = APNAP_OWN_CREATURE_RETURN_FIELD in effect
    choose_type = TYPE_RETURN_FIELD in effect
    if not choose_type and not own_creatures:
        return effect
    if choose_type and own_creatures:
        raise ValueError("APNAP graveyard return requires one exact choice scope")
    capability = APNAP_OWN_CREATURE_RETURN_CAPABILITY if own_creatures else TYPE_RETURN_CAPABILITY
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or capability not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program)
            or not is_closed_type_return_program(program) or item.kind not in {"spell", "spell_copy"}
            or item.context.get("currently_resolving") is not True or item.targets):
        raise ValueError("Public type selection requires its original resolving spell")
    if FrozenMap(effect) == FrozenMap(program.effects[0]):
        return {**effect, "player": host.apnap_order()[0]}
    if own_creatures:
        state = effect.get(APNAP_OWN_CREATURE_RETURN_STATE)
        unbound = {key: val for key, val in effect.items() if key not in {"player", APNAP_OWN_CREATURE_RETURN_STATE}}
        if (FrozenMap(unbound) != FrozenMap(program.effects[0])
                or type(effect[APNAP_OWN_CREATURE_RETURN_FIELD]) is not int
                or not isinstance(state, Mapping) or state.get("stack") != item.ref):
            raise ValueError("APNAP creature return lost its original spell and chooser continuation")
        return effect
    if (set(effect) != set(type_return_effect()) | {"player", "_type_return_order", "_type_return_stack", "_type_return_choices"}
            or {key: effect[key] for key in type_return_effect()} != program.effects[0]
            or effect.get("_type_return_stack") != item.ref or type(effect[TYPE_RETURN_FIELD]) is not int
            or effect[TYPE_RETURN_FIELD] != 1):
        raise ValueError("The public type continuation changed its original stack authority")
    return effect
