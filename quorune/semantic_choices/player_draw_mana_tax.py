"""Semantic choice handler for any-player card-draw mana tax (Phyrexian Tyranny)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.player_draw_mana_tax import (
    APPLY_FIELD,
    CAPABILITY,
    DEPENDENCIES,
    OPERATION,
    tax_cost_vector,
    validate_instruction,
)
from ..semantic_runtime.intents import PayManaCostIntent
from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _validate_bound_effect(effect: Mapping, actor: str, active_seats) -> tuple[str, int, int]:
    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("Draw mana tax continuation effect must be a mapping")
    drawing_player = effect.get("drawing_player")
    if type(drawing_player) is not str or not drawing_player:
        raise SemanticChoiceError("Draw mana tax requires a bound drawing_player")
    if actor != drawing_player:
        raise SemanticChoiceError("Only the drawing player may respond to the draw mana tax")
    if drawing_player not in active_seats:
        raise SemanticChoiceError("Departed drawing player cannot answer the draw mana tax")
    base = {
        "op": effect.get("op"),
        APPLY_FIELD: effect.get(APPLY_FIELD),
        "player": effect.get("player"),
        "cost": effect.get("cost"),
        "life_loss": effect.get("life_loss"),
    }
    if set(effect) != set(base) | {"drawing_player"}:
        raise SemanticChoiceError("Draw mana tax continuation fields are closed")
    try:
        cost_generic, life_loss = validate_instruction(base)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return drawing_player, cost_generic, life_loss


@dataclass(frozen=True, slots=True)
class PlayerDrawManaTaxChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.payment.any_player_draw_mana_tax.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.12", "119.3", "603.2", "608.2c", "800.4a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("drawing_player", "cost", "life_loss")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("legal_actions.choice_schema.legal_values", "stack", "operation", "payable")
    mutation_path: tuple[str, ...] = (
        "semantic_choices.intent_host.pay_mana_cost_intent",
        "semantic_choices.intent_host.apply_life_loss_batch_intent",
    )
    replay_fixture: str = "any-player-draw-mana-tax"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_p1_26",)

    def prepare(self, effect, context):
        drawing_player = effect.get("drawing_player") if isinstance(effect, Mapping) else None
        if isinstance(drawing_player, str) and drawing_player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Drawing player has already left the game."),
            )
        drawing_player, cost_generic, life_loss = _validate_bound_effect(
            effect, context.actor, context.query.active_seats
        )
        cost = tax_cost_vector(cost_generic)
        payable = bool(context.query.cost_is_affordable(drawing_player, cost))
        legal_values = ("decline", "pay") if payable else ("decline",)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Pay {{{cost_generic}}} or lose {life_loss} life.",
                choice=ScalarChoice(field_name="pay", legal_values=legal_values),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "payable": payable,
                    "allow_automatic_decline": not payable,
                    "cost_generic": cost_generic,
                    "life_loss": life_loss,
                    "drawing_player": drawing_player,
                }),
            ),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        drawing_player, cost_generic, life_loss = _validate_bound_effect(
            effect,
            effect.get("drawing_player", ""),
            query.active_seats,
        )
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Draw mana tax response must be a mapping")
        allowed = {"pay", "action", "action_id", "a", "cap", "reason", "plan", "next", "choice_schema"}
        if set(response) - allowed:
            raise SemanticChoiceError("Draw mana tax response has unknown fields")
        if "actor" in response:
            raise SemanticChoiceError("Draw mana tax response cannot override actor")
        decision = response.get("pay")
        if decision == "pay":
            cost = tax_cost_vector(cost_generic)
            if not query.cost_is_affordable(drawing_player, cost):
                raise SemanticChoiceError("Drawing player cannot afford the draw mana tax")
            intent = PayManaCostIntent(
                actor=drawing_player,
                player=drawing_player,
                requirements=cost,
                reason=continuation.note or f"Pay {{{cost_generic}}} for draw tax.",
                event_code="effect.player_draw_mana_tax.paid",
                message=f"{drawing_player} paid {{{cost_generic}}} for draw tax.",
                details=FrozenMap({"cost_generic": cost_generic, "stack": continuation.stack_ref}),
            )
            return SemanticChoiceCompletion(intents=(intent,))
        if decision == "decline":
            intent = LifeLossBatchIntent(
                actor=continuation.semantic_frame.controller,
                players=(drawing_player,),
                amount=life_loss,
                reason=continuation.note or "Declined draw mana tax",
                source_ref=continuation.stack_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,))
        raise SemanticChoiceError("Draw mana tax response must choose 'pay' or 'decline'")
