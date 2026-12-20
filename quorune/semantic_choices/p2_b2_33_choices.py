"""Stage B semantic choice handler for Idris, Soul of the TARDIS (``p2-b2-33``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_33_runtime import (
    IDRIS_IMPRINT_HANDLER_ID,
    IDRIS_IMPRINT_OP,
    IDRIS_IMPRINT_RUNTIME_DEPS,
    IDRIS_NAME,
    IdrisImprintExileIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_idris_artifacts(query: Any, player: str, source_object_id: str) -> FrozenMap:
    """Return mapping of ``ref -> logical_object_id`` for other artifacts controlled by ``player``."""
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=player):
        if row.object_id == source_object_id:
            continue
        if getattr(row, "phased_out", False):
            continue
        types = {str(t).casefold() for t in row.types}
        if "artifact" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class IdrisImprintChoiceHandler:
    operation: str = IDRIS_IMPRINT_OP
    handler_id: str = IDRIS_IMPRINT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("406.1", "603.2", "607.2a", "610.3")
    capability_dependencies: tuple[str, ...] = IDRIS_IMPRINT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_33_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "stack_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "IdrisImprintExileIntent (ConditionalExileBinding + Layer 6/7c UNTIL_SOURCE_LEAVES)",
    )
    replay_fixture: str = "idris-soul-of-the-tardis"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_48",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_oid = effect.get("source_object_id")
        source_logical = effect.get("source_logical_object_id")
        source_ref = effect.get("source_ref")
        stack_ref = effect.get("stack_ref")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
            or type(source_ref) is not str
            or not source_ref
            or type(stack_ref) is not str
            or not stack_ref
        ):
            raise SemanticChoiceError("Idris Imprint effect is malformed")

        # CR 610.3: if Idris left the battlefield before the ETB trigger resolves,
        # nothing is exiled at all.
        src_row = context.query.object(source_ref, zones=("battlefield",))
        if (
            src_row is None
            or src_row.object_id != source_oid
            or src_row.logical_object_id != source_logical
            or getattr(src_row, "phased_out", False)
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"{IDRIS_NAME} left the battlefield before Imprint resolved.",
                ),
            )

        candidates = _eligible_idris_artifacts(context.query, player, source_oid)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other artifact you control to exile.",
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{IDRIS_NAME}: Exile another artifact you control until "
                    f"{IDRIS_NAME} leaves the battlefield."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({
                    "source_ref": source_ref,
                    "controller": player,
                }),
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
        source_oid = effect.get("source_object_id")
        source_logical = effect.get("source_logical_object_id")
        source_ref = effect.get("source_ref")
        stack_ref = effect.get("stack_ref")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
            or type(source_ref) is not str
            or not source_ref
            or type(stack_ref) is not str
            or not stack_ref
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Idris Imprint continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one other artifact you control to exile")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Idris Imprint choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.object_id == source_oid
            or row.controller != player
            or row.logical_object_id != expected_logical
            or getattr(row, "phased_out", False)
            or "artifact" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()

        intent = IdrisImprintExileIntent(
            actor=player,
            stack_ref=stack_ref,
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            source_ref=source_ref,
            target_card_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=f"{IDRIS_NAME} — Imprint",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_33_CHOICE_HANDLERS = (IdrisImprintChoiceHandler(),)

__all__ = [
    "IdrisImprintChoiceHandler",
    "P2_B2_33_CHOICE_HANDLERS",
]
