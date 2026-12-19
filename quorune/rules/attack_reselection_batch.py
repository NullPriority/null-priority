"""Closed self-entry trigger that optionally reselects each attacking creature's recipient."""

from ..replacement.immutable import FrozenMap

CAPABILITY = "combat.attack.reselect_batch_recipients"
FIELD = "reselect_attack_batch"
TEMPLATE = "declare-attackers-entry-reselect-batch-v1"
EFFECT = {"op": "choose_option", "player": "$controller", FIELD: True}
DEPENDENCIES = (
    CAPABILITY,
    "combat.attack.defender",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "trigger.effect.fixed_event",
)


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(FIELD in effect for effect in program.effects):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.event_condition is not None or program.cost_schema is not None
            or program.trigger_limit is not None or program.target_schema is not None
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(EFFECT),)):
        raise ValueError("Batch attack reselection requires its untargeted self-entry trigger")
    return DEPENDENCIES


def bind_reselection_batch(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(EFFECT)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets):
        raise ValueError("Missing original self-entry batch reselection trigger")
    return effect
