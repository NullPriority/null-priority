"""Stage B semantic choice handlers for Overencumbered and Bigger on the Inside (``p2-sb-11``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b1_16_runtime import (
    BIGGER_MANA_COLORS,
    BIGGER_ON_THE_INSIDE_HANDLER_ID,
    BIGGER_ON_THE_INSIDE_OP,
    BIGGER_ON_THE_INSIDE_RUNTIME_DEPS,
    OVERENCUMBERED_COMBAT_HANDLER_ID,
    OVERENCUMBERED_COMBAT_OP,
    OVERENCUMBERED_COMBAT_RUNTIME_DEPS,
    OVERENCUMBERED_NO_ATTACKS_OP,
    BiggerOnTheInsideResolveIntent,
    OverencumberedCombatTaxIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class OverencumberedCombatTaxChoiceHandler:
    operation: str = OVERENCUMBERED_COMBAT_OP
    handler_id: str = OVERENCUMBERED_COMBAT_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("303.4", "507", "508.1c", "603.2", "608.2g")
    capability_dependencies: tuple[str, ...] = OVERENCUMBERED_COMBAT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_16_version",
        "player",
        "artifact_count",
        "can_pay",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "artifact_count",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("OverencumberedCombatTaxIntent",)
    replay_fixture: str = "overencumbered"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_11",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        artifact_count = effect.get("artifact_count")
        if (
            type(player) is not str
            or player not in context.query.active_seats
            or type(artifact_count) is not int
            or artifact_count < 0
        ):
            raise SemanticChoiceError("Overencumbered combat tax effect is malformed")

        can_pay = bool(effect.get("can_pay", False))

        if not can_pay:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=(
                        f"{player} cannot pay {{{artifact_count}}} for Overencumbered; "
                        f"creatures can't attack this combat."
                    ),
                    prepend_effects=(
                        FrozenMap({
                            "op": OVERENCUMBERED_NO_ATTACKS_OP,
                            "player": player,
                            "artifact_count": artifact_count,
                        }),
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Pay {{{artifact_count}}} for Overencumbered "
                    f"({artifact_count} artifact(s) controlled)? If you don't, "
                    f"creatures can't attack this combat."
                ),
                choice=ScalarChoice("pay", ("yes", "no")),
                public_context=FrozenMap({"artifact_count": artifact_count, "player": player}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = effect.get("player")
        artifact_count = effect.get("artifact_count")
        if type(player) is not str or not player or type(artifact_count) is not int or artifact_count < 0:
            raise SemanticChoiceError("Overencumbered combat tax continuation is invalid")

        choice = response.get("pay", "no")
        if choice not in ("yes", "no"):
            raise SemanticChoiceError(f"Overencumbered payment choice must be 'yes' or 'no', got {choice!r}")

        intent = OverencumberedCombatTaxIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            paid=(choice == "yes"),
            artifact_count=artifact_count,
            reason="Overencumbered",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class BiggerOnTheInsideColorChoiceHandler:
    operation: str = BIGGER_ON_THE_INSIDE_OP
    handler_id: str = BIGGER_ON_THE_INSIDE_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("105.1", "605.1a", "702.85a")
    capability_dependencies: tuple[str, ...] = BIGGER_ON_THE_INSIDE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_16_version",
        "player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "player",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("BiggerOnTheInsideResolveIntent",)
    replay_fixture: str = "bigger-on-the-inside"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_11",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player not in context.query.active_seats:
            raise SemanticChoiceError("Bigger on the Inside effect requires an active target player")

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a color to add two mana of that color. "
                    "The next spell you cast this turn has cascade."
                ),
                choice=ScalarChoice("color", BIGGER_MANA_COLORS),
                public_context=FrozenMap({"player": player}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or not player:
            raise SemanticChoiceError("Bigger on the Inside continuation is invalid")

        color = response.get("color")
        if color not in BIGGER_MANA_COLORS:
            raise SemanticChoiceError(f"Choose one color from W, U, B, R, G; got {color!r}")

        intent = BiggerOnTheInsideResolveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            color=color,
            amount=2,
            reason="Bigger on the Inside",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B1_16_CHOICE_HANDLERS = (
    OverencumberedCombatTaxChoiceHandler(),
    BiggerOnTheInsideColorChoiceHandler(),
)

__all__ = [
    "BiggerOnTheInsideColorChoiceHandler",
    "OverencumberedCombatTaxChoiceHandler",
    "P2_B1_16_CHOICE_HANDLERS",
]
