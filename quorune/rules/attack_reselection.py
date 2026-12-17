"""Closed self-entry trigger with a mandatory attacker and optional reselection."""
from ..replacement.immutable import FrozenMap
from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

CAPABILITY = "combat.attack.reselect_recipient"
FIELD = "reselect_attack"
TARGET = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
          "count": 1, "combat_state": "attacking"}
EFFECT = {"op": "choose_option", "player": "$controller", FIELD: "$target.0"}
DEPENDENCIES = (CAPABILITY, "combat.attack.defender", "trigger.event.normalized_zone_change",
                "trigger.placement.apnap", "trigger.effect.fixed_event", "target.revalidate_resolution",
                *direct_target_predicate_capabilities(TARGET))


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(FIELD in effect for effect in program.effects):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.event_condition is not None or program.cost_schema is not None
            or program.trigger_limit is not None or FrozenMap(program.target_schema or {}) != FrozenMap(TARGET)
            or type(program.target_schema["count"]) is not int
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(EFFECT),)):
        raise ValueError("Reselection requires exactly one target attacking creature on self entry")
    return DEPENDENCIES


def bind_reselection(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(EFFECT)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or len(item.targets) != 1):
        raise ValueError("Missing original self-entry reselection trigger")
    return effect
