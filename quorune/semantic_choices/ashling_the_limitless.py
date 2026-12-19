"""Semantic choice handler for Ashling, the Limitless delayed end-step payment."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.ashling_the_limitless import (
    CAPABILITY_TRIGGER,
    END_STEP_PAYMENT_COST_TEXT,
    END_STEP_PAYMENT_HANDLER_ID,
    END_STEP_PAYMENT_OPERATION,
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
class AshlingEndStepPaymentChoiceHandler:
    operation: str = END_STEP_PAYMENT_OPERATION
    handler_id: str = END_STEP_PAYMENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.7", "118.12", "701.17")
    capability_dependencies: tuple[str, ...] = (CAPABILITY_TRIGGER,)
    continuation_fields: tuple[str, ...] = (
        "schema_version",
        "player",
        "token_ref",
        "token_name",
        "pay_cost",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("token_ref", "token_name", "pay_cost")
    mutation_path: tuple[str, ...] = ("battlefield", "graveyard")
    replay_fixture: str = "ashling-the-limitless-end-step-pay"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_ashling_unbound",)

    def prepare(self, effect, context):
        actor = effect.get("player") or context.actor
        token_ref = effect.get("token_ref")
        token_name = effect.get("token_name", "")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Ashling end-step choice requires a resolved controller seat")
        if type(token_ref) is not str or not token_ref:
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                auto_continue=AutoContinue("The copied Elemental token is no longer on the battlefield."),
            )
        continuation = FrozenMap({
            "op": END_STEP_PAYMENT_OPERATION,
            "schema_version": 1,
            "player": actor,
            "token_ref": token_ref,
            "token_name": token_name,
            "pay_cost": END_STEP_PAYMENT_COST_TEXT,
        })
        request = SemanticChoiceRequest(
            prompt=(
                f"Pay {END_STEP_PAYMENT_COST_TEXT} to keep {token_name or 'the token'}, "
                "or sacrifice it."
            ),
            choice=ScalarChoice(
                field_name="decision",
                value_type="str",
                legal_values=("pay", "sacrifice"),
            ),
            public_context=FrozenMap({
                "token_ref": token_ref,
                "token_name": token_name,
                "pay_cost": END_STEP_PAYMENT_COST_TEXT,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        del query
        eff = continuation.effect
        decision = response.get("decision")
        if decision not in ("pay", "sacrifice"):
            raise SemanticChoiceError("Must choose 'pay' or 'sacrifice' for Ashling's token")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": END_STEP_PAYMENT_OPERATION,
                    "player": eff["player"],
                    "token_ref": eff["token_ref"],
                    "accept_pay": decision == "pay",
                    "pay_cost": eff["pay_cost"],
                }),
            )
        )
