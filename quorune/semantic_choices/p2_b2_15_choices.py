"""Stage B semantic choice handler for Renegade Silent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_15_runtime import (
    RENEGADE_SILENT_APPLY_OP,
    RENEGADE_SILENT_CHOICE_HANDLER_ID,
    RENEGADE_SILENT_END_STEP_OP,
    RENEGADE_SILENT_RUNTIME_DEPS,
    RenegadeSilentEndStepIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _is_legal_opponent_creature(row: Any, actor: str) -> bool:
    if row.phased_out or row.controller == actor:
        return False
    types = {str(t).casefold() for t in row.types}
    if "creature" not in types:
        return False
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords or "hexproof" in keywords:
        return False
    return True


def _eligible_goad_targets(query: Any, actor: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if _is_legal_opponent_creature(row, actor):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class RenegadeSilentEndStepChoiceHandler:
    operation: str = RENEGADE_SILENT_END_STEP_OP
    handler_id: str = RENEGADE_SILENT_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1a", "603.2", "608.2b", "701.15", "702.26")
    capability_dependencies: tuple[str, ...] = RENEGADE_SILENT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_15_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("_apply_goad", "PlaceCountersIntent", "phase_out_permanent")
    replay_fixture: str = "renegade-silent"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_30",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Renegade Silent end-step effect is malformed")
        candidates = _eligible_goad_targets(context.query, player)
        if not candidates:
            apply_effect = FrozenMap({
                "op": RENEGADE_SILENT_APPLY_OP,
                "p2_b2_15_version": 1,
                "source_object_id": effect.get("source_object_id"),
                "source_logical_object_id": effect.get("source_logical_object_id"),
                "source_ref": effect.get("source_ref"),
                "target_ref": None,
                "target_logical_object_id": None,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal creature you don't control to goad.",
                    prepend_effects=(apply_effect,),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Goad up to one target creature you don't control. "
                    "Then put a +1/+1 counter on Renegade Silent and it phases out."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Renegade Silent continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one creature you don't control")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Renegade Silent"
        )
        if not selected:
            intent = RenegadeSilentEndStepIntent(
                actor=player,
                stack_ref=continuation.stack_ref,
                source_object_id=effect.get("source_object_id"),
                source_logical_object_id=effect.get("source_logical_object_id"),
                source_ref=effect.get("source_ref"),
                target_ref=None,
                target_logical_object_id=None,
                reason=reason,
            )
            return SemanticChoiceCompletion(intents=(intent,))
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Renegade Silent goad target")
        expected_logical = candidates[ref]
        intent = RenegadeSilentEndStepIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=effect.get("source_object_id"),
            source_logical_object_id=effect.get("source_logical_object_id"),
            source_ref=effect.get("source_ref"),
            target_ref=ref,
            target_logical_object_id=expected_logical,
            reason=reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = [
    "RenegadeSilentEndStepChoiceHandler",
]
