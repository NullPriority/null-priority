from __future__ import annotations

"""Scope for the fixed controller's self-entry Recruit instruction."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects

OPERATION = "recruit"
MECHANIC = "fixed-recruit"
CAPABILITY = "hand.recruit.fixed_controller"
TEMPLATE = "fixed-controller-recruit-v1"
COMPILED_EFFECT = FrozenMap({"op": OPERATION, "player": "$controller", "version": 1})
STAGE_FIELD = "_recruit_stage"
STAGE_FIELDS = {
    "draw": set(),
    "discard": set(),
    "choose_discard": {"_hand", "_stack_label"},
    "token": {"_discards"},
}


def recruit_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    if (target_schema is None and MECHANIC in mechanic_ids and len(effects) == 1
            and isinstance(effects[0], Mapping) and FrozenMap(effects[0]) == COMPILED_EFFECT
            and type(effects[0]["version"]) is int):
        return (CAPABILITY,)
    return ()


def is_closed_recruit_program(program):
    return (
        program.event == "permanent.enter.self"
        and program.active_zone == "battlefield"
        and program.event_condition is None and program.cost_schema is None
        and not program.handlers and not program.requires_arbiter
        and CAPABILITY in program.capability_dependencies
        and bool(recruit_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                           mechanic_ids=program.coverage))
    )


def recruit_program_dependencies(program):
    if not any(effect['op'].casefold() == OPERATION for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if not is_closed_recruit_program(program):
        raise ValueError("Recruit requires a complete standalone self-entry program")
    return (CAPABILITY,)


def validate_recruit_stage(effect, actor):
    stage = effect.get(STAGE_FIELD)
    if (type(stage) is not str or stage not in STAGE_FIELDS
            or set(effect) != set(COMPILED_EFFECT) | {STAGE_FIELD} | STAGE_FIELDS[stage]
            or effect["op"] != OPERATION or effect["player"] != actor
            or type(effect["version"]) is not int or effect["version"] != 1
            or type(actor) is not str or not actor or actor.startswith("$")):
        raise ValueError("Recruit continuation does not match its bound participant and stage")
    return stage


def bind_recruit_instruction(item, effect, program):
    context = item.context
    identity = context.get("card_object_identity")
    incarnation = context.get("card_zone_change_counter")
    if (program is None or not is_closed_recruit_program(program)
            or item.kind != "triggered_ability" or item.targets
            or context.get("event") != "permanent.enter"
            or context.get("from") == "battlefield" or context.get("to") != "battlefield"
            or not item.source_object_id or type(incarnation) is not int or incarnation < 1
            or identity != f"{item.source_object_id}@{incarnation}"
            or effect.get("player") != item.controller):
        raise ValueError("Recruit requires its registered self-entry occurrence")
    if STAGE_FIELD not in effect:
        if (FrozenMap(effect) != FrozenMap({**COMPILED_EFFECT, "player": item.controller})
                or type(effect["version"]) is not int):
            raise ValueError("Recruit requires its exact compiled instruction")
        return {**dict(effect), STAGE_FIELD: "draw"}
    validate_recruit_stage(effect, item.controller)
    return effect
