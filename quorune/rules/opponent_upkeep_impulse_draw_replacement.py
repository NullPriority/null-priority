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
from .rdup_2_common import validate_trigger_program
from .rdup_4_common import validate_bound_trigger_program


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
    error = "Opponent upkeep impulse draw replacement requires its exact untargeted upkeep trigger"
    if not isinstance(program.ability_id, str) or not program.ability_id.startswith("trigger:"):
        raise ValueError(error)
    return validate_trigger_program(
        program,
        event=EVENT,
        event_condition=CONDITION,
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error=error,
    )


def bind_opponent_upkeep_impulse_draw_replacement(host, item, effects) -> list[dict] | None:
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    error_message = "Opponent upkeep impulse draw replacement lost its original ability or committed upkeep event"
    validate_bound_trigger_program(
        host,
        item,
        effects,
        program_dependencies_fn=program_dependencies,
        expected_effects=(instruction(),),
        error_message=error_message,
    )
    try:
        target_player = item.context.get("player")
        if (
            item.targets
            or item.context.get("event") != EVENT
            or item.context.get("step") != "upkeep"
            or type(target_player) is not str
            or target_player not in host.state.players
            or target_player == item.controller
        ):
            raise ValueError(error_message)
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
