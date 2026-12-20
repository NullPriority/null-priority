"""Stage B semantic choice handler for Gallifrey Stands (``p2-b2-36``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_36_runtime import (
    GALLIFREY_NAME,
    GALLIFREY_PUT_HANDLER_ID,
    GALLIFREY_PUT_OP,
    GALLIFREY_RUNTIME_DEPS,
    GallifreyUpkeepPutIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_hand_doctors(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("hand",), owner=player):
        types = {str(t).casefold() for t in row.types}
        subtypes = {str(s).casefold() for s in row.subtypes}
        if "creature" in types and "doctor" in subtypes:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class GallifreyUpkeepPutChoiceHandler:
    operation: str = GALLIFREY_PUT_OP
    handler_id: str = GALLIFREY_PUT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("104.2b", "503.1", "603.3", "608.2c")
    capability_dependencies: tuple[str, ...] = GALLIFREY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_36_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(hand -> battlefield)",)
    replay_fixture: str = "gallifrey-stands"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_51",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Gallifrey Stands upkeep effect is malformed")
        candidates = _eligible_hand_doctors(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No Doctor creature card in your hand.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may put a Doctor creature card from your hand onto the battlefield.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap({}),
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
            raise SemanticChoiceError("Gallifrey Stands upkeep continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one Doctor creature card from your hand")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Gallifrey Stands Doctor choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("hand",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or "doctor" not in {str(s).casefold() for s in row.subtypes}
        ):
            return SemanticChoiceCompletion()
        intent = GallifreyUpkeepPutIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else GALLIFREY_NAME
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = ["GallifreyUpkeepPutChoiceHandler"]
