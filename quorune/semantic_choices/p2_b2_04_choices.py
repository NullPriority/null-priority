"""Stage B semantic choice handler for Innocuous Researcher's end-step trigger."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_04_runtime import (
    INNOCUOUS_END_STEP_HANDLER_ID,
    INNOCUOUS_END_STEP_OP,
    INNOCUOUS_END_STEP_RUNTIME_DEPS,
    InnocuousResearcherEndStepIntent,
)
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class InnocuousResearcherEndStepChoiceHandler:
    operation: str = INNOCUOUS_END_STEP_OP
    handler_id: str = INNOCUOUS_END_STEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.2", "513.1", "603.2", "611.2b")
    capability_dependencies: tuple[str, ...] = INNOCUOUS_END_STEP_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = ("p2_b2_04_version", "player", "optional")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("InnocuousResearcherEndStepIntent",)
    replay_fixture: str = "innocuous-researcher-end-step"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_19",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Innocuous Researcher end-step effect is malformed")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "You may untap all lands you control. If you do, "
                    "you can't cast spells until your next turn."
                ),
                choice=ScalarChoice(
                    "choice",
                    legal_values=("untap", "decline"),
                ),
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
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Innocuous Researcher end-step continuation is invalid")
        choice = response.get("choice")
        if choice not in {"untap", "decline"}:
            raise SemanticChoiceError("Innocuous Researcher end-step requires 'untap' or 'decline'")
        if choice != "untap":
            return SemanticChoiceCompletion()
        intent = InnocuousResearcherEndStepIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            reason="Innocuous Researcher",
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = ["InnocuousResearcherEndStepChoiceHandler"]
