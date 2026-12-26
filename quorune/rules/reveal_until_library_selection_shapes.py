from __future__ import annotations

from ..reveal_until_library_selection_model import (
    REVEAL_UNTIL_MECHANIC,reveal_until_selection_payload_dependencies,
)


def reveal_until_library_selection_node_capabilities(*,effects,target_schema,mechanic_ids):
    if REVEAL_UNTIL_MECHANIC not in mechanic_ids or target_schema is not None or len(effects)!=1:return ()
    try:required = reveal_until_selection_payload_dependencies(effects[0])
    except (TypeError,ValueError,KeyError):return ()
    return required if effects[0].get('player')=='$controller' else ()


def is_closed_reveal_until_library_selection_program(program):
    required = reveal_until_library_selection_node_capabilities(effects=program.effects,
        target_schema=program.target_schema,mechanic_ids=program.coverage)
    return bool(required) and set(required)<=set(program.capability_dependencies)


REVEAL_SUSPEND_VERSION = 6
REVEAL_SUSPEND_CAPABILITY = "trigger.enter.reveal_nonland_mana_value_three_suspend"
REVEAL_SUSPEND_DEPENDENCIES = (
    REVEAL_SUSPEND_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
    "trigger.event.normalized_zone_change", "library.select.reveal_until_controller",
    "library.select.fixed_controller", "zone.change.destination_replacement",
    "counter.placement.quantity_replacement", "casting.lifecycle.fixed_zone_cast",
    "casting.permission.one_shot_exile_without_mana",
)
REVEAL_SUSPEND_MECHANICS = ("cr-603-handling-triggered-abilities", "reveal-until-suspend-on-arrival")


def reveal_suspension_effect():
    return {
        "op": "exile", "cast_spell_suspend_version": REVEAL_SUSPEND_VERSION,
        "reveal_until": "nonland", "minimum_mana_value": 3, "with_time_counters": 3,
        "remainder": "library_bottom_random", "grant_suspend": "if_absent",
    }


def matches_reveal_suspension(effect):
    return (effect == reveal_suspension_effect()
            and all(type(effect[key]) is int for key in (
                "cast_spell_suspend_version", "minimum_mana_value", "with_time_counters",
            )))


def reveal_suspension_capabilities(effects, target_schema, mechanics):
    allowed = {*REVEAL_SUSPEND_MECHANICS, "current_ability_fragment_required",
               "generated_oracle_ir", "triggered_ability"}
    if (target_schema is not None or len(effects) != 1 or not matches_reveal_suspension(effects[0])
            or not set(REVEAL_SUSPEND_MECHANICS) <= set(mechanics) <= allowed):
        return ()
    return REVEAL_SUSPEND_DEPENDENCIES


def require_reveal_suspension_program(program, required):
    if (required != REVEAL_SUSPEND_DEPENDENCIES or program.event != "permanent.enter.self"
            or program.active_zone != "battlefield" or program.event_condition is not None
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or program.provenance.get("granted_only") or "current_ability_fragment_required" not in program.coverage):
        raise ValueError("Revealed suspension requires one untargeted, unconditional self-entry")
    return required
