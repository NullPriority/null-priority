"""Closed targeted creature preparation handler (Skycoach Waypoint)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .context import SemanticNodeError

TARGET_BECOME_PREPARED_OPERATION = "target_creature_become_prepared"
TARGET_BECOME_PREPARED_MECHANIC = "target-creature-become-prepared"
TARGET_BECOME_PREPARED_CAPABILITY = "card.preparation.target_creature"
TARGET_BECOME_PREPARED_TEMPLATE = "target-creature-become-prepared-v1"
_CREATURE_TARGET_SCHEMA = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["creature"],
    "count": 1,
}


def target_become_prepared_effect() -> dict[str, Any]:
    return {"op": TARGET_BECOME_PREPARED_OPERATION, "card": "$target.0"}


def target_become_prepared_target_schema() -> dict[str, Any]:
    return dict(_CREATURE_TARGET_SCHEMA)


def target_become_prepared_template(text: str):
    import re

    normalized = " ".join(text.strip().split())
    if re.fullmatch(r"Target creature becomes prepared\.?", normalized, re.IGNORECASE) is None:
        return None
    return (
        TARGET_BECOME_PREPARED_TEMPLATE,
        (target_become_prepared_effect(),),
        target_become_prepared_target_schema(),
        (TARGET_BECOME_PREPARED_MECHANIC, "cr-115-targets"),
    )


def target_become_prepared_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        TARGET_BECOME_PREPARED_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == TARGET_BECOME_PREPARED_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        TARGET_BECOME_PREPARED_MECHANIC not in mechanics
        or len(effects) != 1
        or thaw_value(effects[0]) != target_become_prepared_effect()
        or thaw_value(target_schema) != _CREATURE_TARGET_SCHEMA
        or type(target_schema["count"]) is not int
    ):
        return ()
    return (
        TARGET_BECOME_PREPARED_CAPABILITY,
        "card.preparation.source_result",
        "target.revalidate_resolution",
    )


def target_become_prepared_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        TARGET_BECOME_PREPARED_MECHANIC not in program.coverage
        and TARGET_BECOME_PREPARED_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == TARGET_BECOME_PREPARED_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = target_become_prepared_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Target creature becomes prepared requires its exact creature target and effect")
    return required


def is_closed_target_become_prepared_program(program) -> bool:
    owners = target_become_prepared_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class TargetBecomePreparedIntent:
    actor: str
    card_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.card_ref, self.reason)):
            raise ValueError("Target-become-prepared intent requires actor, card_ref, and reason")


@dataclass(frozen=True, slots=True)
class TargetBecomePreparedHandler:
    operation: str = TARGET_BECOME_PREPARED_OPERATION
    handler_id: str = "generic.target-creature-become-prepared.v1"
    schema_version: int = 1
    family: str = TARGET_BECOME_PREPARED_CAPABILITY
    rule_references: tuple[str, ...] = ("608.2b", "723.2a", "723.2b")
    capability_dependencies: tuple[str, ...] = (
        "card.preparation.source_result",
        "target.revalidate_resolution",
    )

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "card", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or type(effect.get("card")) is not str
            or not effect["card"]
        ):
            raise SemanticNodeError("Target-become-prepared fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = TargetBecomePreparedIntent(
                actor=context.actor,
                card_ref=effect["card"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_target_become_prepared(host: Any, intent: TargetBecomePreparedIntent) -> bool:
    from ..preparation import become_prepared

    target = host._resolve_object(intent.actor, intent.card_ref, zones={"battlefield"})
    if target.phased_out:
        raise GameRuleError("Target-become-prepared target cannot be phased out")
    return become_prepared(host, target)
