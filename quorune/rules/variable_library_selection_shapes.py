from __future__ import annotations

from ..variable_library_selection_model import (
    VARIABLE_LIBRARY_SELECTION_MECHANIC, variable_library_selection_payload_dependencies,
    uses_actual_mana_spent_library_selection, uses_combat_damage_creature_land_selection,
    uses_combat_damage_reveal_artifact, uses_devotion_library_win,
    uses_combat_damage_subtype_entry, uses_kicked_land_count_selection,
)


def variable_library_selection_node_capabilities(*,effects,target_schema,mechanic_ids):
    if VARIABLE_LIBRARY_SELECTION_MECHANIC not in mechanic_ids or target_schema is not None or len(effects)!=1:return ()
    try:required=variable_library_selection_payload_dependencies(effects[0])
    except (TypeError,ValueError,KeyError):return ()
    return required if effects[0].get('player')=='$controller' else ()


def actual_mana_spent_library_runtime_dependencies(program):
    if (
        (program.event, program.active_zone) != ("resolve", "stack")
        or not program.ability_id.startswith("spell:") or program.handlers
        or len(program.effects) != 1 or not uses_actual_mana_spent_library_selection(program.effects[0])
    ):
        raise ValueError("Actual payment library selection requires the original ordinary spell")
    required = variable_library_selection_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Actual payment selection requires the original paid receipt and complete private result")
    return required


def is_closed_variable_library_selection_program(program):
    required=variable_library_selection_node_capabilities(effects=program.effects,
        target_schema=program.target_schema,mechanic_ids=program.coverage)
    if any(uses_devotion_library_win(effect) for effect in program.effects):
        try:
            required = devotion_library_win_runtime_dependencies(program)
        except (TypeError, ValueError):
            return False
    if any(uses_combat_damage_creature_land_selection(effect) or uses_combat_damage_subtype_entry(effect)
           or uses_combat_damage_reveal_artifact(effect)
           for effect in program.effects):
        try:
            required = combat_damage_creature_land_runtime_dependencies(program)
        except (TypeError, ValueError):
            return False
    if any(uses_kicked_land_count_selection(effect) for effect in program.effects):
        try:
            required = kicked_land_count_selection_runtime_dependencies(program)
        except (TypeError, ValueError):
            return False
    return bool(required) and set(required)<=set(program.capability_dependencies)


def kicked_land_count_selection_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if not any(uses_kicked_land_count_selection(effect) for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or not isinstance(program.ability_id, str) or not program.ability_id.startswith("spell:")
            or program.handlers or program.target_schema is not None or program.event_condition is not None
            or len(program.effects) != 1 or not uses_kicked_land_count_selection(program.effects[0])):
        raise ValueError("Kicked land-count inspection requires its original untargeted resolving spell")
    return variable_library_selection_payload_dependencies(program.effects[0])


def combat_damage_creature_land_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from .event_player_targets import is_source_combat_damage_player_binding
    from ..variable_library_selection_model import (
        combat_damage_creature_land_selection_effect, combat_damage_reveal_artifact_effect,
        validate_combat_damage_subtype_entry,
    )
    from ..replacement.immutable import FrozenMap

    if not any(uses_combat_damage_creature_land_selection(effect) or uses_combat_damage_subtype_entry(effect)
               or uses_combat_damage_reveal_artifact(effect)
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (program.active_zone != "battlefield" or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or len(program.effects) != 1
            or not is_source_combat_damage_player_binding(program.event, program.event_condition)):
        raise ValueError("Public combat damage entry requires its original source combat damage trigger")
    effect, = program.effects
    if uses_combat_damage_subtype_entry(effect):
        validate_combat_damage_subtype_entry(effect)
        if effect["player"] != "$controller" or type(effect["look_count"]) is int:
            raise ValueError("Public combat damage subtype entry needs its original unsampled damage receipt")
    elif uses_combat_damage_reveal_artifact(effect):
        if FrozenMap(effect) != FrozenMap(combat_damage_reveal_artifact_effect()):
            raise ValueError("Public combat damage artifact reveal needs its original unsampled damage receipt")
    elif FrozenMap(effect) != FrozenMap(combat_damage_creature_land_selection_effect()):
        raise ValueError("Public creature and land entry needs its original damage and partition")
    return variable_library_selection_payload_dependencies(effect)


def devotion_library_win_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if not any(uses_devotion_library_win(effect) for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or len(program.effects) != 1 or not uses_devotion_library_win(program.effects[0])
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None):
        raise ValueError("Devotion library selection requires one complete self-entry trigger")
    return variable_library_selection_payload_dependencies(program.effects[0])
