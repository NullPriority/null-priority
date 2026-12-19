"""Closed life-loss trigger when an opponent targets the source permanent (CR 603.2 / 119.3)."""
from __future__ import annotations

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from .stack_controller_payment_shapes import source_opponent_target_announcement_condition_is_closed
from .target_announcements import TARGET_ANNOUNCEMENT_CAPABILITY, TARGET_ANNOUNCEMENT_EVENT


MECHANIC = "source-opponent-target-life-loss"
TEMPLATE = "source-opponent-target-life-loss-v1"
DEPENDENCIES = (
    TARGET_ANNOUNCEMENT_CAPABILITY,
    "life.change.effect",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def stack_controller_life_loss_effect(amount: int) -> dict[str, object]:
    if type(amount) is not int or not 1 <= amount <= 10:
        raise ValueError("Source opponent target life loss requires a bounded positive integer amount")
    return {"op": "lose_life", "player": "$context.stack_controller", "amount": amount}


def uses_stack_controller_life_loss(effect) -> bool:
    return (
        isinstance(effect, Mapping)
        and set(effect) == {"op", "player", "amount"}
        and effect.get("op") == "lose_life"
        and effect.get("player") == "$context.stack_controller"
    )


def node_capabilities(effects, target_schema, mechanics) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1 or not uses_stack_controller_life_loss(effects[0]):
        return ()
    try:
        expected = stack_controller_life_loss_effect(effects[0]["amount"])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES if thaw_value(effects[0]) == expected else ()


def program_dependencies(program) -> tuple[str, ...]:
    marked = MECHANIC in getattr(program, "coverage", ()) or any(
        uses_stack_controller_life_loss(effect) for effect in getattr(program, "effects", ())
    )
    if not marked:
        return ()
    required = node_capabilities(program.effects, program.target_schema, program.coverage)
    if (
        not required
        or program.event != TARGET_ANNOUNCEMENT_EVENT
        or program.active_zone != "battlefield"
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or not source_opponent_target_announcement_condition_is_closed(program.event_condition)
    ):
        raise ValueError("Source opponent target life loss requires the opponent targeting this incarnation")
    return required
