"""Closed roll-d4 Treasure creation and pass-control-right handler (Bucknard's Everfull Purse)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..rules.source_references import SourceReferenceSpec
from .context import SemanticNodeError

ROLL_D4_TREASURES_PASS_RIGHT_OPERATION = "roll_d4_treasures_and_pass_control_right"
ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC = "roll-d4-treasures-and-pass-control-right"
ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY = "random.die.roll_d4_treasures_and_pass_right"
ROLL_D4_TREASURES_PASS_RIGHT_TEMPLATE = "roll-d4-treasures-and-pass-control-right-v1"


def roll_d4_treasures_pass_right_effect() -> dict[str, Any]:
    return {"op": ROLL_D4_TREASURES_PASS_RIGHT_OPERATION, "source": "$source"}


def roll_d4_treasures_pass_right_template(text: str, *, source_name: str):
    import re

    normalized = " ".join(text.strip().split()).replace("’", "'")
    head = normalized[:70]
    if ("\u017f" not in head and "\u212a" not in head
            and head.lower() != "roll a d4 and create a number of treasure tokens equal to the result. "):
        return None
    source = SourceReferenceSpec(source_name).regex_pattern
    if re.fullmatch(
        rf"Roll a d4 and create a number of Treasure tokens equal to the result\. "
        rf"The player to your right gains control of (?:{source}|this artifact)\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        ROLL_D4_TREASURES_PASS_RIGHT_TEMPLATE,
        (roll_d4_treasures_pass_right_effect(),),
        None,
        (
            ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC,
            "cr-706-rolling-a-die",
            "cr-111-tokens",
            "cr-613-interaction-of-continuous-effects",
        ),
    )


def roll_d4_treasures_pass_right_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == ROLL_D4_TREASURES_PASS_RIGHT_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC not in mechanics
        or target_schema is not None
        or len(effects) != 1
        or thaw_value(effects[0]) != roll_d4_treasures_pass_right_effect()
    ):
        return ()
    return (
        ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY,
        "continuous.control.fixed_resolution",
        "token.creation.fixed_definition",
    )


def roll_d4_treasures_pass_right_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC not in program.coverage
        and ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == ROLL_D4_TREASURES_PASS_RIGHT_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = roll_d4_treasures_pass_right_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Roll-d4 Treasure and pass-right requires its exact untargeted effect")
    return required


def is_closed_roll_d4_treasures_pass_right_program(program) -> bool:
    owners = roll_d4_treasures_pass_right_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


def player_to_right(host: Any, actor: str) -> str | None:
    """Return the active player immediately to actor's right (reverse turn order, CR 800.4a)."""
    order = tuple(getattr(host.state, "turn_order", None) or host.active_seats)
    if actor not in order:
        return None
    active = set(host.active_seats)
    idx = order.index(actor)
    n = len(order)
    for offset in range(1, n):
        candidate = order[(idx - offset) % n]
        if candidate in active and candidate != actor:
            return candidate
    return None


@dataclass(frozen=True, slots=True)
class RollD4TreasuresPassRightIntent:
    actor: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.reason)):
            raise ValueError("Roll-d4 Treasure pass-right intent requires actor, source_ref, and reason")


@dataclass(frozen=True, slots=True)
class RollD4TreasuresPassRightHandler:
    operation: str = ROLL_D4_TREASURES_PASS_RIGHT_OPERATION
    handler_id: str = "generic.roll-d4-treasures-and-pass-control-right.v1"
    schema_version: int = 1
    family: str = ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY
    rule_references: tuple[str, ...] = ("111.10a", "608.2b", "613.1b", "706.2", "800.4a")
    capability_dependencies: tuple[str, ...] = (
        "continuous.control.fixed_resolution",
        "token.creation.fixed_definition",
    )

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "source", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or type(effect.get("source")) is not str
            or not effect["source"]
        ):
            raise SemanticNodeError("Roll-d4 Treasure pass-right fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = RollD4TreasuresPassRightIntent(
                actor=context.actor,
                source_ref=effect["source"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_roll_d4_treasures_pass_right(
    host: Any, intent: RollD4TreasuresPassRightIntent,
) -> tuple[int, str | None]:
    from ..fixed_token_production import treasure_token_effect
    from ..rules.night_shift_dice import roll_adjusted_game_die
    from ..token_creation import create_tokens

    item = next((frame for frame in reversed(host.state.stack) if frame.context.get("currently_resolving") is True), None)
    if item is None:
        raise GameRuleError("Roll-d4 Treasure pass-right requires a resolving stack item")
    roll = roll_adjusted_game_die(host, item, sides=4, instruction_pointer=0)
    count = roll.single_result
    spec = treasure_token_effect(1)
    create_tokens(
        host,
        intent.actor,
        name=spec["name"],
        quantity=count,
        characteristics=spec["characteristics"],
        reason=intent.reason,
    )
    recipient = player_to_right(host, intent.actor)
    src_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    transferred_to: str | None = None
    if (
        recipient is not None
        and src_card is not None
        and src_card.zone == "battlefield"
        and not src_card.phased_out
    ):
        host.change_control(src_card.object_id, recipient, reason=intent.reason)
        transferred_to = recipient
    return count, transferred_to
