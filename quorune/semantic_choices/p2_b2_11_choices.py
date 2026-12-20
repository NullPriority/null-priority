"""Stage B semantic choice handler for Day of the Moon (``p2-b2-11``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_11_runtime import (
    DAY_OF_THE_MOON_HANDLER_ID,
    DAY_OF_THE_MOON_OP,
    DAY_OF_THE_MOON_RUNTIME_DEPS,
    DayOfTheMoonChapterIntent,
)
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class DayOfTheMoonChoiceHandler:
    operation: str = DAY_OF_THE_MOON_OP
    handler_id: str = DAY_OF_THE_MOON_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("201.3", "608.2d", "701.38", "714.3")
    capability_dependencies: tuple[str, ...] = DAY_OF_THE_MOON_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_11_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.type",
    )
    mutation_path: tuple[str, ...] = (
        "DayOfTheMoonChapterIntent",
        "execute_day_of_the_moon_intent",
        "_apply_goad",
    )
    replay_fixture: str = "day-of-the-moon"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_26",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
        ):
            raise SemanticChoiceError("Day of the Moon chapter effect is malformed")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a creature card name, then goad all creatures "
                    "with a name chosen for Day of the Moon."
                ),
                choice=ScalarChoice(
                    field_name="card_name",
                    value_type="card_name",
                    nonempty=True,
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": self.operation,
                }),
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
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
        ):
            raise SemanticChoiceError("Day of the Moon continuation is invalid")
        raw_name = str(response.get("card_name") or "").strip()
        if not raw_name:
            raise SemanticChoiceError("Choose a creature card name")
        canonical = query.canonical_card_name(raw_name)
        if canonical is None:
            raise SemanticChoiceError(f"{raw_name!r} is not a recognized Magic card name")
        intent = DayOfTheMoonChapterIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            chosen_name=canonical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Day of the Moon"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = ["DayOfTheMoonChoiceHandler"]
