"""Closed turn-scoped opponent graveyard arrival life loss (Duskmantle Guildmage)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import thaw_value
from .context import SemanticNodeError

TURN_GRAVEYARD_LOSS_OPERATION = "schedule_turn_opponent_graveyard_life_loss"
TURN_GRAVEYARD_LOSS_MECHANIC = "turn-opponent-graveyard-life-loss"
TURN_GRAVEYARD_LOSS_CAPABILITY = "trigger.delayed.turn_opponent_graveyard_life_loss"
TURN_GRAVEYARD_LOSS_TEMPLATE = "turn-opponent-graveyard-life-loss-v1"
TURN_GRAVEYARD_LOSS_CONDITION_FIELD = "turn_opponent_graveyard_life_loss"
_LABEL = "Whenever a card is put into an opponent's graveyard from anywhere this turn, that player loses 1 life."


def turn_graveyard_loss_effect() -> dict[str, Any]:
    return {"op": TURN_GRAVEYARD_LOSS_OPERATION}


def turn_graveyard_loss_template(text: str):
    import re

    normalized = " ".join(text.strip().split()).replace("’", "'")
    if re.fullmatch(
        r"Whenever a card is put into an opponent's graveyard from anywhere this turn, that player loses 1 life\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        TURN_GRAVEYARD_LOSS_TEMPLATE,
        (turn_graveyard_loss_effect(),),
        None,
        (
            TURN_GRAVEYARD_LOSS_MECHANIC,
            "cr-119-life",
            "cr-603-handling-triggered-abilities",
        ),
    )


def turn_graveyard_loss_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        TURN_GRAVEYARD_LOSS_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == TURN_GRAVEYARD_LOSS_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        TURN_GRAVEYARD_LOSS_MECHANIC not in mechanics
        or target_schema is not None
        or len(effects) != 1
        or thaw_value(effects[0]) != turn_graveyard_loss_effect()
    ):
        return ()
    return (
        TURN_GRAVEYARD_LOSS_CAPABILITY,
        "life.change.effect",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
    )


def turn_graveyard_loss_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        TURN_GRAVEYARD_LOSS_MECHANIC not in program.coverage
        and TURN_GRAVEYARD_LOSS_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == TURN_GRAVEYARD_LOSS_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = turn_graveyard_loss_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Turn opponent graveyard life loss requires its exact untargeted effect")
    return required


def is_closed_turn_graveyard_loss_program(program) -> bool:
    owners = turn_graveyard_loss_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class ScheduleTurnGraveyardLossIntent:
    actor: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.reason)):
            raise ValueError("Turn graveyard loss intent requires actor and reason")


@dataclass(frozen=True, slots=True)
class ScheduleTurnGraveyardLossHandler:
    operation: str = TURN_GRAVEYARD_LOSS_OPERATION
    handler_id: str = "generic.schedule-turn-opponent-graveyard-life-loss.v1"
    schema_version: int = 1
    family: str = TURN_GRAVEYARD_LOSS_CAPABILITY
    rule_references: tuple[str, ...] = ("119.3", "404.1", "603.7", "608.2b")
    capability_dependencies: tuple[str, ...] = (
        "life.change.effect",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
    )

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
        ):
            raise SemanticNodeError("Turn graveyard loss fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = ScheduleTurnGraveyardLossIntent(
                actor=context.actor,
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_schedule_turn_graveyard_loss(host: Any, intent: ScheduleTurnGraveyardLossIntent) -> str:
    from ..trigger_processing import schedule_delayed_trigger

    return schedule_delayed_trigger(
        host,
        controller=intent.actor,
        label=_LABEL,
        event_kind="card.enter_graveyard",
        condition={TURN_GRAVEYARD_LOSS_CONDITION_FIELD: 1},
        stack_template={
            "label": _LABEL,
            "context": {
                "dynamic_effects": [],
            },
        },
        once=False,
        expires_turn_sequence=host.state.turn_sequence,
    ).ref


def collect_turn_opponent_graveyard_losses(host: Any, context: Mapping[str, Any], pending: list[Any]) -> None:
    if not host.state.delayed_triggers:
        return
    owner_seat = context.get("owner")
    if type(owner_seat) is not str or not owner_seat:
        return
    from ..trigger_processing import TriggerProcessingOwner

    trigger_owner = TriggerProcessingOwner(host)
    for trigger in trigger_owner._active_delays():
        if (
            trigger.event_kind == "card.enter_graveyard"
            and trigger.condition.get(TURN_GRAVEYARD_LOSS_CONDITION_FIELD) == 1
            and trigger.expires_turn_sequence == host.state.turn_sequence
            and owner_seat != trigger.controller
            and owner_seat in host.active_seats
        ):
            item = trigger_owner.materialize_delayed_trigger(trigger, event_context=context)
            item.context["dynamic_effects"] = [
                {"op": "life", "player": owner_seat, "delta": -1}
            ]
            pending.append(item)


def expire_turn_opponent_graveyard_losses(state: Any) -> None:
    for trigger in state.delayed_triggers:
        if (
            trigger.active
            and trigger.event_kind == "card.enter_graveyard"
            and trigger.condition.get(TURN_GRAVEYARD_LOSS_CONDITION_FIELD) == 1
        ):
            trigger.active = False
