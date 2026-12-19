"""Semantic choice handler for Sycorax Commander's APNAP villainous choice."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.sycorax_commander import (
    APPLY_FIELD,
    DEPENDENCIES,
    OPERATION,
    OPTION_A,
    OPTION_B,
    instruction,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _round_options(stack_ref: str, player: str) -> tuple[str, str]:
    return (
        f"A. {OPTION_A} ({stack_ref}/{player})",
        f"B. {OPTION_B} ({stack_ref}/{player})",
    )


@dataclass(frozen=True, slots=True)
class SycoraxVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = OPERATION
    handler_id: str = "choice.effect.sycorax-villainous-choice.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.4", "701.55a", "701.55b", "701.55c")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "order", "current_player", "stack_ref")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("discard_hand_draw_minus_one_or_hand_count_damage",)
    replay_fixture: str = "sycorax-commander"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_exile_cast",)

    def prepare(self, effect, context):
        controller = context.stack_controller
        if "order" not in effect:
            if (
                type(effect.get("schema_version")) is not int
                or FrozenMap(effect) != FrozenMap(instruction(controller))
                or context.actor != controller
                or controller not in context.query.active_seats
            ):
                raise SemanticChoiceError("Only the resolving controller starts the villainous choice")
            opponents = tuple(p for p in context.query.apnap_order if p != controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(effect),
                    auto_continue=AutoContinue(reason="No opponents face a villainous choice."),
                )
            first = FrozenMap({
                **effect,
                "order": opponents,
                "current_player": opponents[0],
                "stack_ref": context.stack_ref,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Order villainous choices", prepend_effects=(first,)),
            )

        order = tuple(effect["order"])
        current_player = effect["current_player"]
        if (
            not order
            or current_player not in order
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != current_player
        ):
            raise SemanticChoiceError("Wrong actor for Sycorax Commander villainous choice")
        if current_player not in context.query.active_seats:
            remaining = tuple(p for p in order[order.index(current_player) + 1:] if p in context.query.active_seats)
            next_effects = (
                (FrozenMap({**effect, "order": remaining, "current_player": remaining[0]}),)
                if remaining else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Skip departed opponent", prepend_effects=next_effects),
            )
        options = _round_options(context.stack_ref, current_player)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Face a villainous choice: discard your hand and draw that many cards minus one, or take damage equal to your hand size.",
                choice=ScalarChoice("value", options),
            ),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        order = tuple(effect["order"])
        current_player = effect["current_player"]
        options = _round_options(effect["stack_ref"], current_player)
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose one of the two villainous options")
        branch = "wheel" if choice == options[0] else "damage"
        prepended = [
            FrozenMap({
                "op": "move",
                APPLY_FIELD: 1,
                "branch": branch,
                "opponent": current_player,
            }),
        ]
        idx = order.index(current_player)
        remaining = tuple(p for p in order[idx + 1:] if p in query.active_seats)
        if remaining:
            prepended.append(
                FrozenMap({
                    **effect,
                    "order": remaining,
                    "current_player": remaining[0],
                })
            )
        return SemanticChoiceCompletion(prepend_effects=tuple(prepended))
