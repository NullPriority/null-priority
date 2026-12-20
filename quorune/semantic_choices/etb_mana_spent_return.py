"""Semantic choice handler for Astelli Reclaimer's ETB mana-spent graveyard return."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.etb_mana_spent_return import (
    APPLY_FIELD,
    DEPENDENCIES,
    EFFECT_OP,
    OPERATION,
    validate_instruction,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _validate_bound_effect(effect: Mapping, actor: str, active_seats) -> tuple[int, tuple[str, ...]]:
    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("ETB mana-spent return continuation effect must be a mapping")
    if actor not in active_seats:
        raise SemanticChoiceError("Controller has left the game")
    base_keys = {
        "op",
        APPLY_FIELD,
        "controller",
        "destination",
        "max_mana_value_source",
        "types_none",
        "permanent_only",
    }
    if set(effect) != base_keys | {"_max_mana_value", "_legal_refs"}:
        raise SemanticChoiceError("ETB mana-spent return continuation fields are closed")
    try:
        validate_instruction({k: effect[k] for k in base_keys})
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    max_mv = effect.get("_max_mana_value")
    if type(max_mv) is not int or max_mv < 0:
        raise SemanticChoiceError("ETB mana-spent return max_mana_value must be a nonnegative integer")
    legal_refs = effect.get("_legal_refs")
    if (
        not isinstance(legal_refs, (tuple, list))
        or any(type(ref) is not str or not ref for ref in legal_refs)
        or len(legal_refs) != len(set(legal_refs))
    ):
        raise SemanticChoiceError("ETB mana-spent return legal_refs must be unique strings")
    return max_mv, tuple(legal_refs)


@dataclass(frozen=True, slots=True)
class EtbManaSpentReturnChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.graveyard.etb_mana_spent_return.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("110.4", "115.1", "400.7d", "603.2", "608.2b")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("_max_mana_value", "_legal_refs")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("legal_actions.choice_schema.legal_refs", "stack", "operation", "max_mana_value")
    mutation_path: tuple[str, ...] = ("quorune.rules.etb_mana_spent_return.apply_etb_mana_spent_return",)
    replay_fixture: str = "etb-mana-spent-graveyard-return"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_p1_26",)

    def prepare(self, effect, context):
        if context.actor != context.stack_controller:
            raise SemanticChoiceError("Only the trigger controller may choose the graveyard return target")
        max_mv, legal_refs = _validate_bound_effect(effect, context.actor, context.query.active_seats)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No legal graveyard target with mana value X or less."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose a noncreature, nonland permanent card with mana value "
                    f"{max_mv} or less from your graveyard to return to the battlefield."
                ),
                choice=ObjectChoice(
                    field_name="card",
                    legal_refs=legal_refs,
                    zones=("graveyard",),
                    minimum=1,
                    maximum=1,
                    owner_relation="you",
                    controller_relation="you",
                    visibility="public",
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "max_mana_value": max_mv,
                    "controller": context.actor,
                }),
            ),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        max_mv, legal_refs = _validate_bound_effect(effect, actor, query.active_seats)
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("ETB mana-spent return response must be a mapping")
        allowed = {"card", "action", "action_id", "a", "cap", "reason", "plan", "next", "choice_schema"}
        if set(response) - allowed:
            raise SemanticChoiceError("ETB mana-spent return response has unknown fields")
        chosen = response.get("card")
        if type(chosen) is not str or chosen not in legal_refs:
            raise SemanticChoiceError("Chosen card is not a legal noncreature, nonland target with mana value X or less")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": EFFECT_OP,
                    APPLY_FIELD: 1,
                    "card": chosen,
                }),
            ),
        )
