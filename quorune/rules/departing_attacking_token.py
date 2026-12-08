from __future__ import annotations

"""Use one departing creature token's authenticated prior attack state."""

from ..native_rules import native
from ..permanent_event_state_model import STATE_QUALIFIED_ZONE_CAPABILITY
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


FIELD = "departing_token_attack_state_result"
CAPABILITY = "trigger.result.departing_creature_token_attack_branch"
TEMPLATE = "departing-creature-token-draw-or-opponent-life-v1"
DEPENDENCIES = (
    CAPABILITY, STATE_QUALIFIED_ZONE_CAPABILITY, "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.draw.library_to_hand", "life.change.effect",
)


def condition():
    return {"all": [
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "token", "op": "eq", "value": True},
        {"field": "permanent_state_version", "op": "eq", "value": 1},
    ]}


def effect():
    return {"op": "draw", "player": "$controller", "count": 1, "private": True, FIELD: 1}


def departing_attacking_token_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("permanent.leave", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or program.handlers or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None or program.requires_arbiter
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition()) or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != FrozenMap(effect()) or type(program.effects[0].get(FIELD)) is not int):
        raise ValueError("The token departure result requires its complete prior-state controller trigger")
    return DEPENDENCIES


def bind_departing_attacking_token(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or item.context.get("currently_resolving") is not True
            or not item.context.get("card_object_identity")
            or program is None or CAPABILITY not in program.capability_dependencies
            or not departing_attacking_token_dependencies(program) or not host.semantic_program_is_current_trusted(program)
            or FrozenMap(raw) != FrozenMap(program.effects[0])):
        raise ValueError("The token departure lost its original public attacking-state result")
    if native.departed_creature_token_was_attacking(item.context):
        return {key: value for key, value in raw.items() if key != FIELD}
    return {"op": "lose_life_each_opponent", "amount": 1}
