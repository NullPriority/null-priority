"""Lower mandatory draw-to-exile policies to typed replacement results."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Mapping, TYPE_CHECKING

from ..linked_ability_exile_model import LINKED_ABILITY_EXILE_CAPABILITY
from ..linked_exile_return_model import validate_linked_ability_binding
from ..replacement import ReplacementClass, ReplacementEffect
from ..replacement.operations import (
    EXILE_TURN_PLAY_DRAW_RESULT,
    LINKED_EXILE_TURN_PLAY_DRAW_RESULT,
    ExileTopForTurnPlayInsteadOfDraw,
    LinkedExileDrawInsteadOfDraw,
)
from ..rules.linked_exile_play import OPPOSING_DRAW_CAPABILITY, OPPOSING_DRAW_PAIR, is_opposing_draw_pair
from .context import SemanticNodeError

if TYPE_CHECKING:
    from .draw_replacements import DrawReplacementSourceContext


HANDLER_ID = "replacement.draw.result.exile_top_turn_play.v1"
CAPABILITY = "zone.draw.replacement.exile_top_turn_play"
DEPENDENCIES = (CAPABILITY, "zone.draw.result_generated_ordering", "zone.impulse_access.fixed")

LINKED_DRAW_EXILE_PLAY_HANDLER_ID = "replacement.draw.result.linked_exile_turn_play.v1"
LINKED_DRAW_EXILE_PLAY_CAPABILITY = "zone.draw.replacement.linked_exile_turn_play"
_LINKED_DRAW_DEPENDENCIES = (
    "zone.draw.result_generated_ordering",
    LINKED_ABILITY_EXILE_CAPABILITY,
    "zone.exile.linked_landfall_play",
    "zone.change.destination_replacement",
)
LINKED_DRAW_EXILE_PLAY_DEPENDENCIES = (LINKED_DRAW_EXILE_PLAY_CAPABILITY, *_LINKED_DRAW_DEPENDENCIES)

OPPOSING_DRAW_HANDLER_ID = "replacement.draw.result.opponent_top_face_down_linked_play.v1"
OPPOSING_DRAW_DEPENDENCIES = (OPPOSING_DRAW_CAPABILITY, *_LINKED_DRAW_DEPENDENCIES)


def draw_exile_play_descriptor():
    return {
        "handler_id": HANDLER_ID, "schema_version": 1, "event": "draw",
        "condition": {"affected_player_relation": "source_controller"},
        "modification": {"operation": EXILE_TURN_PLAY_DRAW_RESULT},
    }


def linked_draw_exile_play_descriptor(ability_pair: str):
    validate_linked_ability_binding(ability_pair)
    if is_opposing_draw_pair(ability_pair):
        raise ValueError("A private opposing draw cannot supply public same-turn play")
    return {
        "handler_id": LINKED_DRAW_EXILE_PLAY_HANDLER_ID,
        "schema_version": 1,
        "event": "draw",
        "condition": {"affected_player_relation": "any_player"},
        "modification": {
            "operation": LINKED_EXILE_TURN_PLAY_DRAW_RESULT,
            "ability_pair": ability_pair,
        },
    }


def opposing_draw_descriptor():
    return {
        "handler_id": OPPOSING_DRAW_HANDLER_ID,
        "requires_complete_card_program": True,
        "schema_version": 1,
        "event": "draw",
        "condition": {"affected_player_relation": "any_player"},
        "modification": {
            "operation": "exile_opponent_top_face_down_linked_play",
            "ability_pair": OPPOSING_DRAW_PAIR,
        },
    }


@dataclass(frozen=True, slots=True)
class DrawExilePlayReplacementHandler:
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.draw.exile_turn_play_result"
    event: str = "draw"
    rule_references: tuple[str, ...] = ("121.2", "121.7", "614.1a", "614.6", "616.1", "400.7")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        if (not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int
                or dict(descriptor) != draw_exile_play_descriptor()):
            raise SemanticNodeError("Draw exile play requires its exact mandatory controller replacement")

    def replacement_effect(self, descriptor: Mapping[str, Any], context: DrawReplacementSourceContext) -> ReplacementEffect:
        self.validate(descriptor)
        if not context.source_controller:
            raise SemanticNodeError("Draw exile play requires the current source controller")
        source = f"{context.source_object_id}@{context.source_zone_change_counter}"
        component = context.component_id or "printed"
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{source}:{component}", source_id=source,
            event_kind=self.event, replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}, "player": {"eq": context.source_controller}},
            operations=(ExileTopForTurnPlayInsteadOfDraw(),),
            label=f"{context.source_ref}: exile the top cards with play permission",
        )

    def lower(self, descriptor: Mapping[str, Any], context: DrawReplacementSourceContext) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


@dataclass(frozen=True, slots=True)
class LinkedDrawExilePlayReplacementHandler:
    label: ClassVar[str] = "exile drawn card face up linked to source"
    handler_id: str = LINKED_DRAW_EXILE_PLAY_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.draw.linked_exile_turn_play_result"
    event: str = "draw"
    rule_references: tuple[str, ...] = ("121.2", "121.7", "607.2a", "614.1a", "614.6", "616.1", "400.7")
    capability_dependencies: tuple[str, ...] = LINKED_DRAW_EXILE_PLAY_DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> str:
        if not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int:
            raise SemanticNodeError("Linked draw exile requires its exact closed descriptor")
        mod = descriptor.get("modification")
        ability_pair = mod.get("ability_pair") if isinstance(mod, Mapping) else None
        try:
            expected = linked_draw_exile_play_descriptor(ability_pair)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if dict(descriptor) != expected:
            raise SemanticNodeError("Linked draw exile requires its exact any-player replacement")
        return ability_pair

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: DrawReplacementSourceContext,
    ) -> ReplacementEffect:
        ability_pair = self.validate(descriptor)
        source = f"{context.source_object_id}@{context.source_zone_change_counter}"
        component = context.component_id or "printed"
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{source}:{component}",
            source_id=source,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}},
            operations=(
                LinkedExileDrawInsteadOfDraw(
                    source_object_id=context.source_object_id,
                    source_logical_object_id=source,
                    ability_pair=ability_pair,
                ),
            ),
            label=f"{context.source_ref}: {self.label}",
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: DrawReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


@dataclass(frozen=True, slots=True)
class OpposingDrawReplacementHandler(LinkedDrawExilePlayReplacementHandler):
    """The draw collector enumerates active opponents for this mandatory result."""

    label: ClassVar[str] = "exile the top card face down"
    handler_id: str = OPPOSING_DRAW_HANDLER_ID
    family: str = "replacement.draw.opponent_top_face_down_linked_play"
    rule_references: tuple[str, ...] = ("121.2", "406.3", "607.2a", "614.11", "616.1")
    capability_dependencies: tuple[str, ...] = OPPOSING_DRAW_DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> str:
        if (not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int
                or descriptor.get("requires_complete_card_program") is not True
                or dict(descriptor) != opposing_draw_descriptor()):
            raise SemanticNodeError("Private draw exile requires the exact opponent-library replacement")
        return OPPOSING_DRAW_PAIR
