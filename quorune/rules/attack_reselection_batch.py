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


TARGETED = {**EFFECT, FIELD: "targets"}
ATTACKERS = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
             "combat_state": "attacking", "min": 0, "max": 2}
TARGET_DEPS = (*DEPENDENCIES, "target.revalidate_resolution", "state_query.permanent.public_state_predicate",
               "trigger.etb.declare_attackers_reselect_up_to_two")


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(FIELD in effect for effect in program.effects):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.event_condition is not None or program.cost_schema is not None
            or program.trigger_limit is not None):
        raise ValueError("Batch attack reselection requires its self-entry trigger")
    effects = tuple(map(FrozenMap, program.effects))
    if program.target_schema is None and effects == (FrozenMap(EFFECT),):
        return DEPENDENCIES
    if (FrozenMap(program.target_schema or {}) == FrozenMap(ATTACKERS)
            and type(program.target_schema["min"]) is int and type(program.target_schema["max"]) is int
            and effects == (FrozenMap(TARGETED),)):
        return TARGET_DEPS
    raise ValueError("Batch attack reselection lost its original target bounds")


def _matches_instruction(item, program, effect):
    original = program.effects[0]
    if "_pending_attackers" not in effect:
        return FrozenMap(effect) == FrozenMap(original)
    # The continuation carries authenticated, previously captured identities.
    # Only a suffix of the original selection may remain after a player answers.
    pending = effect["_pending_attackers"]
    if not isinstance(pending, (list, tuple)) or not pending:
        return False
    if any(not isinstance(row, (tuple, list)) or len(row) != 3 or
           not all(isinstance(value, str) and value for value in row) for row in pending):
        return False
    refs = [row[0] for row in pending]
    if len(set(refs)) != len(refs):
        return False
    if original[FIELD] == "targets" and (len(refs) >= len(item.targets) or not set(refs) <= set(item.targets)):
        return False
    bound = {k: v for k, v in effect.items() if k != "_pending_attackers"}
    return FrozenMap(bound) == FrozenMap({**original, "player": item.controller})


def bind_reselection_batch(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not (required := runtime_dependencies(program)) or not set(required) <= set(program.capability_dependencies)
            or not _matches_instruction(item, program, effect)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or len(item.targets) > (2 if required == TARGET_DEPS else 0)):
        raise ValueError("Missing original self-entry batch reselection trigger")
    return effect
