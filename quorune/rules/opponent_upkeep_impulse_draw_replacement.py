"""Opponent-upkeep trigger replacing that opponent's next draw this turn with impulse exile."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..drawing.scheduled_draw_results import schedule_next_draw_replacement
from ..errors import GameRuleError
from ..next_draw_replacement_model import (
    EXILE_TOP_PLAY_THIS_TURN_RESULT,
    NEXT_DRAW_REPLACEMENT_CAPABILITY,
    NextDrawResult,
    ResolvedNextDrawReplacement,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


FIELD = "opponent_upkeep_impulse_draw_replacement"
TEMPLATE = "opponent-upkeep-next-draw-impulse-exile-v1"
EVENT = "step.begin"
CONDITION = {
    "all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
    ]
}
DEPENDENCIES = (
    NEXT_DRAW_REPLACEMENT_CAPABILITY,
    "zone.impulse_access.fixed",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def instruction() -> dict:
    return {"op": "choose_objects", FIELD: 1}


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or thaw_value(FrozenMap(program.event_condition or {})) != CONDITION
        or not isinstance(program.ability_id, str)
        or not program.ability_id.startswith("trigger:")
        or program.handlers
        or program.trigger_limit is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or tuple(thaw_value(FrozenMap(effect)) for effect in program.effects) != (instruction(),)
    ):
        raise ValueError("Opponent upkeep impulse draw replacement requires its exact untargeted upkeep trigger")
    return DEPENDENCIES


def bind_opponent_upkeep_impulse_draw_replacement(host, item, effects) -> list[dict] | None:
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        target_player = item.context.get("player")
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") != EVENT
            or item.context.get("step") != "upkeep"
            or tuple(thaw_value(FrozenMap(effect)) for effect in effects) != (instruction(),)
            or type(target_player) is not str
            or target_player not in host.state.players
            or target_player == item.controller
        ):
            raise ValueError("Opponent upkeep impulse draw replacement lost its original ability or committed upkeep event")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    rule = ResolvedNextDrawReplacement(
        effect_id=host._next_ref("DR"),
        source_id=item.ref,
        timestamp=host._next_zone_timestamp(),
        controller=target_player,
        result=NextDrawResult(EXILE_TOP_PLAY_THIS_TURN_RESULT, {}),
        source_ref=host._stack_source_ref(item),
    )
    schedule_next_draw_replacement(host.state, rule)
    host._log(
        target_player,
        "draw.replacement.created",
        "A replacement applies to this player's next draw this turn.",
        {"effect_id": rule.effect_id, "source": rule.source_id, "controller": rule.controller},
        importance=1,
    )
    return []
