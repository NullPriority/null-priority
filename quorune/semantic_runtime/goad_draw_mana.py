"""Closed targeted opponent-creature goad, controller draw, and add {R} (Red Death, Shipwrecker)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .context import SemanticNodeError

GOAD_DRAW_ADD_RED_OPERATION = "goad_target_draw_and_add_red"
GOAD_DRAW_ADD_RED_MECHANIC = "goad-target-draw-and-add-red"
GOAD_DRAW_ADD_RED_CAPABILITY = "combat.goad.target_controller_draw_and_add_mana"
GOAD_DRAW_ADD_RED_TEMPLATE = "goad-target-draw-and-add-red-v1"
_OPPONENT_CREATURE_TARGET_SCHEMA = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["creature"],
    "controller": "opponent",
    "count": 1,
}


def goad_draw_add_red_effect() -> dict[str, Any]:
    return {"op": GOAD_DRAW_ADD_RED_OPERATION, "card": "$target.0"}


def goad_draw_add_red_target_schema() -> dict[str, Any]:
    return dict(_OPPONENT_CREATURE_TARGET_SCHEMA)


def goad_draw_add_red_template(text: str):
    import re

    normalized = " ".join(text.strip().split())
    if re.fullmatch(
        r"Goad target creature an opponent controls\. That player draws a card\. You add \{R\}\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        GOAD_DRAW_ADD_RED_TEMPLATE,
        (goad_draw_add_red_effect(),),
        goad_draw_add_red_target_schema(),
        (
            GOAD_DRAW_ADD_RED_MECHANIC,
            "cr-121-drawing-a-card",
            "cr-701-goad",
            "cr-115-targets",
        ),
    )


def goad_draw_add_red_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        GOAD_DRAW_ADD_RED_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == GOAD_DRAW_ADD_RED_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        GOAD_DRAW_ADD_RED_MECHANIC not in mechanics
        or len(effects) != 1
        or thaw_value(effects[0]) != goad_draw_add_red_effect()
        or thaw_value(target_schema) != _OPPONENT_CREATURE_TARGET_SCHEMA
        or type(target_schema["count"]) is not int
    ):
        return ()
    return (
        GOAD_DRAW_ADD_RED_CAPABILITY,
        "combat.goad.fixed_instruction",
        "mana.activated.fixed_output",
        "target.revalidate_resolution",
        "zone.draw.library_to_hand",
    )


def goad_draw_add_red_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        GOAD_DRAW_ADD_RED_MECHANIC not in program.coverage
        and GOAD_DRAW_ADD_RED_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == GOAD_DRAW_ADD_RED_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = goad_draw_add_red_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Goad-draw-add-red requires its exact opponent creature target and effect")
    return required


def is_closed_goad_draw_add_red_program(program) -> bool:
    owners = goad_draw_add_red_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class GoadDrawAddRedIntent:
    actor: str
    card_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.card_ref, self.reason)):
            raise ValueError("Goad-draw-add-red intent requires actor, card_ref, and reason")


@dataclass(frozen=True, slots=True)
class GoadDrawAddRedHandler:
    operation: str = GOAD_DRAW_ADD_RED_OPERATION
    handler_id: str = "generic.goad-target-draw-and-add-red.v1"
    schema_version: int = 1
    family: str = GOAD_DRAW_ADD_RED_CAPABILITY
    rule_references: tuple[str, ...] = ("106.1", "121.1", "605.1a", "608.2b", "701.38")
    capability_dependencies: tuple[str, ...] = (
        "combat.goad.fixed_instruction",
        "mana.activated.fixed_output",
        "target.revalidate_resolution",
        "zone.draw.library_to_hand",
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
            raise SemanticNodeError("Goad-draw-add-red fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = GoadDrawAddRedIntent(
                actor=context.actor,
                card_ref=effect["card"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_goad_draw_add_red(host: Any, intent: GoadDrawAddRedIntent) -> tuple[str, str]:
    from ..effect_runtime.state_and_permissions import _apply_goad
    from ..mana_provenance import add_mana

    item = next((frame for frame in reversed(host.state.stack) if frame.context.get("currently_resolving") is True), None)
    if item is None:
        raise GameRuleError("Goad-draw-add-red requires a resolving stack item")
    target = host._resolve_object(intent.actor, intent.card_ref, zones={"battlefield"})
    if target.phased_out:
        raise GameRuleError("Goad-draw-add-red target cannot be phased out")
    target_controller = target.controller
    if target_controller == intent.actor:
        raise GameRuleError("Goad-draw-add-red target must be controlled by an opponent")
    _apply_goad(
        host,
        {"op": "goad", "card": target.ref},
        actor=intent.actor,
        operation="goad",
        reason=intent.reason,
    )
    if target_controller in host.active_seats:
        host.draw(target_controller, 1, reason=intent.reason, private=True)
    src_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    player = host.state.players[intent.actor]
    add_mana(
        player,
        {"R": 1},
        source_ref=src_card.ref if src_card is not None else None,
        producer_identity=(
            (src_card.object_id, src_card.logical_object_id) if src_card is not None else None
        ),
    )
    host._log(
        intent.actor,
        "mana.produce",
        f"{intent.actor} added {{R}}.",
        {"player": intent.actor, "mana": {"R": 1}, "reason": intent.reason},
        changed_players=[intent.actor],
    )
    return target.ref, target_controller
