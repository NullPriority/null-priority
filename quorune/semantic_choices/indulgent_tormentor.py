"""Semantic choice handler for Indulgent Tormentor's opponent tribute decision."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.indulgent_tormentor import (
    CAPABILITY,
    HANDLER_ID,
    OPERATION,
    validate_bound_effect,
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
class IndulgentTormentorChoiceHandler:
    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("119.4", "121.1", "603.2", "608.2c", "701.14a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "drawer", "life_amount", "draw_count",
        "_options",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("drawer", "life_amount", "draw_count")
    mutation_path: tuple[str, ...] = ("draw", "life", "sacrifice")
    replay_fixture: str = "indulgent-tormentor"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave10_three_cards",)

    def prepare(self, effect, context):
        try:
            data = validate_bound_effect(effect)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        opponent = data["player"]
        drawer = data["drawer"]
        life_amount = data["life_amount"]
        draw_count = data["draw_count"]
        if opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                None,
                FrozenMap(data),
                auto_continue=AutoContinue("Target opponent is no longer in the game."),
            )
        creatures = tuple(
            sorted(
                obj.ref
                for obj in context.query.objects(zones=("battlefield",), controller=opponent)
                if "creature" in {str(t).lower() for t in obj.types}
            )
        )
        can_pay_life = context.query.player_life_for_payment(opponent) >= life_amount
        options: list[str] = ["decline"]
        if can_pay_life:
            options.append("pay_life")
        for ref in creatures:
            options.append(f"sacrifice:{ref}")
        if len(options) == 1:
            # Opponent can neither sacrifice a creature nor pay the life cost.
            return SemanticChoicePreparation(
                None,
                FrozenMap(data),
                auto_continue=AutoContinue(
                    "Target opponent cannot sacrifice a creature or pay life; controller draws.",
                    prepend_effects=(FrozenMap({"op": "draw", "player": drawer, "count": draw_count}),),
                ),
            )
        continuation = FrozenMap({**data, "_options": tuple(options)})
        request = SemanticChoiceRequest(
            prompt=(
                f"Sacrifice a creature or pay {life_amount} life, "
                f"or {drawer} draws {draw_count} card(s)."
            ),
            choice=ScalarChoice(field_name="choice", legal_values=tuple(options)),
            public_context=FrozenMap({
                "drawer": drawer,
                "life_amount": life_amount,
                "draw_count": draw_count,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        effect = continuation.effect
        allowed = tuple(effect.get("_options") or ())
        choice = response.get("choice")
        if choice not in allowed:
            raise SemanticChoiceError("Choose one offered Indulgent Tormentor option")
        opponent = effect["player"]
        drawer = effect["drawer"]
        life_amount = effect["life_amount"]
        draw_count = effect["draw_count"]
        if choice == "decline":
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap({"op": "draw", "player": drawer, "count": draw_count}),)
            )
        if choice == "pay_life":
            if query.player_life_for_payment(opponent) < life_amount:
                raise SemanticChoiceError("Target opponent can no longer pay that much life")
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap({"op": "life", "player": opponent, "delta": -life_amount}),)
            )
        if choice.startswith("sacrifice:"):
            ref = choice.removeprefix("sacrifice:")
            obj = query.object(ref, zones=("battlefield",))
            if (
                obj is None
                or obj.controller != opponent
                or "creature" not in {str(t).lower() for t in obj.types}
            ):
                raise SemanticChoiceError("Chosen creature is no longer controlled by the opponent")
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap({"op": "sacrifice", "player": opponent, "card": ref}),)
            )
        raise SemanticChoiceError("Unsupported Indulgent Tormentor choice")
