"""Semantic choice handler for Strata Scythe's Imprint ETB ability."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.strata_scythe_runtime import (
    STRATA_SCYTHE_IMPRINT_HANDLER_ID,
    STRATA_SCYTHE_IMPRINT_OP,
    STRATA_SCYTHE_IMPRINT_RUNTIME_DEPS,
    STRATA_SCYTHE_NAME,
    StrataScytheImprintIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_library_lands(query: Any, player: str) -> FrozenMap:
    candidates: dict[str, str] = {}
    for row in query.objects(zones=("library",)):
        if row.owner != player:
            continue
        if "land" not in {str(t).casefold() for t in row.types}:
            continue
        candidates[row.ref] = row.logical_object_id
    return FrozenMap(candidates)


@dataclass(frozen=True, slots=True)
class StrataScytheImprintChoiceHandler:
    operation: str = STRATA_SCYTHE_IMPRINT_OP
    handler_id: str = STRATA_SCYTHE_IMPRINT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "406.1", "603.2", "607.2a", "701.23a", "701.23b", "701.24a")
    capability_dependencies: tuple[str, ...] = STRATA_SCYTHE_IMPRINT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "strata_scythe_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "stack_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("controller library land card candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "StrataScytheImprintIntent (exile land card from library + link + shuffle)",
    )
    replay_fixture: str = "strata-scythe"
    test_modules: tuple[str, ...] = ("tests.test_strata_scythe",)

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
            raise SemanticChoiceError("Strata Scythe Imprint effect is malformed")

        candidates = _eligible_library_lands(context.query, player)
        if not candidates:
            # CR 701.24a: Even when no land cards exist in the library, still shuffle.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap({})}),
                auto_continue=AutoContinue(
                    reason="No land cards in your library; shuffle your library.",
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{STRATA_SCYTHE_NAME}: Search your library for a land card, "
                    "exile it, then shuffle."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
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
            raise SemanticChoiceError("Strata Scythe Imprint continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one land card from your library to exile")

        if not selected:
            # CR 701.23b: Fail to find — still shuffle library.
            return SemanticChoiceCompletion(
                intents=(
                    StrataScytheImprintIntent(
                        actor=player,
                        stack_ref=stack_ref,
                        source_object_id=source_oid,
                        source_logical_object_id=source_logical,
                        source_ref=source_ref,
                        target_card_ref=None,
                        expected_logical_object_id=None,
                        reason=f"{STRATA_SCYTHE_NAME} — Imprint (fail to find)",
                    ),
                )
            )

        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Strata Scythe Imprint choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("library",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "land" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion(
                intents=(
                    StrataScytheImprintIntent(
                        actor=player,
                        stack_ref=stack_ref,
                        source_object_id=source_oid,
                        source_logical_object_id=source_logical,
                        source_ref=source_ref,
                        target_card_ref=None,
                        expected_logical_object_id=None,
                        reason=f"{STRATA_SCYTHE_NAME} — Imprint (no longer legal)",
                    ),
                )
            )

        return SemanticChoiceCompletion(
            intents=(
                StrataScytheImprintIntent(
                    actor=player,
                    stack_ref=stack_ref,
                    source_object_id=source_oid,
                    source_logical_object_id=source_logical,
                    source_ref=source_ref,
                    target_card_ref=ref,
                    expected_logical_object_id=expected_logical,
                    reason=f"{STRATA_SCYTHE_NAME} — Imprint",
                ),
            )
        )


STRATA_SCYTHE_CHOICE_HANDLERS = (StrataScytheImprintChoiceHandler(),)

__all__ = [
    "STRATA_SCYTHE_CHOICE_HANDLERS",
    "StrataScytheImprintChoiceHandler",
]
