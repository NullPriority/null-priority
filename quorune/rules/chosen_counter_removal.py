"""Bind chosen kinds to the existing target and canonical counter-removal owners."""
from collections.abc import Mapping
from ..chosen_counter_removal_model import (
    ChosenCounterRemovalSpec, CHOSEN_COUNTER_REMOVAL_OPERATION,
    CHOSEN_COUNTER_REMOVAL_CAPABILITY, CHOSEN_COUNTER_REMOVAL_MECHANIC,
    CHOSEN_COUNTER_QUANTITIES_CAPABILITY, CHOSEN_COUNTER_QUANTITIES_VERSION,
)


def chosen_counter_removal_payload_dependencies(effect):
    ChosenCounterRemovalSpec.decode(effect)
    return (
        CHOSEN_COUNTER_REMOVAL_CAPABILITY, 'counter.removal.fixed_effect', 'target.revalidate_resolution',
        *((CHOSEN_COUNTER_QUANTITIES_CAPABILITY,)
          if effect["schema_version"] == CHOSEN_COUNTER_QUANTITIES_VERSION else ()),
    )


def _target_schema_is_closed(schema, *, quantities=False):
    from ..compiler.direct_target import direct_permanent_target_spec
    return (isinstance(schema, Mapping) and type(schema.get('count')) is int
            and any(dict(schema) == direct_permanent_target_spec(subject).to_target_schema()
                    for subject in (('target permanent',) if quantities else ('target permanent', 'target nonland permanent'))))


def uses_bounded_counter_removal(value):
    from .effect_shape_walkers import nested_effects

    return any(effect.get("op") == CHOSEN_COUNTER_REMOVAL_OPERATION
               and effect.get("schema_version") == CHOSEN_COUNTER_QUANTITIES_VERSION
               for effect in nested_effects(value))


def bounded_counter_removal_modes_match(*, event, active_zone, event_condition, target_schema):
    from .event_player_targets import is_source_combat_damage_player_binding

    return (
        active_zone == "battlefield" and is_source_combat_damage_player_binding(event, event_condition)
        and all(type(target_schema.get(key)) is int and target_schema[key] == 1
                for key in ("mode_count", "min_modes", "max_modes"))
    )


def chosen_counter_removal_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (len(effects) != 1 or CHOSEN_COUNTER_REMOVAL_MECHANIC not in mechanic_ids
            or not _target_schema_is_closed(target_schema, quantities=uses_bounded_counter_removal(effects))):
        return ()
    try:return chosen_counter_removal_payload_dependencies(effects[0])
    except (TypeError, ValueError):return ()


def is_closed_chosen_counter_removal_program(program):
    required = chosen_counter_removal_node_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    return bool(required) and set(required) <= set(program.capability_dependencies)


def chosen_counter_removal_runtime_dependencies(program):
    required = set()
    def visit(value):
        if isinstance(value, Mapping):
            if value.get('op') == CHOSEN_COUNTER_REMOVAL_OPERATION:
                required.update(chosen_counter_removal_payload_dependencies(value))
                if not _target_schema_is_closed(program.target_schema, quantities=uses_bounded_counter_removal(value)):
                    raise ValueError('Chosen counter removal requires one complete permanent target')
            for child in value.values():visit(child)
        elif isinstance(value, (tuple, list)):
            for child in value:visit(child)
    visit(program.effects)
    if uses_bounded_counter_removal(program.target_schema):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if (program.handlers or program.effects or program.cost_schema is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or not bounded_counter_removal_modes_match(
                    event=program.event, active_zone=program.active_zone,
                    event_condition=program.event_condition, target_schema=program.target_schema,
                )):
            raise ValueError("Modal quantity removal requires its exact source combat-damage choice")
        required.update((
            CHOSEN_COUNTER_QUANTITIES_CAPABILITY, "trigger.event.normalized_damage",
            "trigger.effect.fixed_event", "trigger.placement.apnap",
        ))
    return tuple(sorted(required))
