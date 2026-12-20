"""Stage B semantic choice handler for Charnel Serenade (``p2-b2-23``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_23_runtime import (
    CHARNEL_REANIMATE_HANDLER_ID,
    CHARNEL_REANIMATE_OP,
    CHARNEL_RUNTIME_DEPS,
    CharnelSerenadeReanimateIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_charnel_candidates(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class CharnelSerenadeReanimateChoiceHandler:
    operation: str = CHARNEL_REANIMATE_OP
    handler_id: str = CHARNEL_REANIMATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1h", "122.6a", "608.2c")
    capability_dependencies: tuple[str, ...] = CHARNEL_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_23_version",
        "player",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent with EffectEntryCounter(finality)",)
    replay_fixture: str = "charnel-serenade"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_36",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "finality")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "finality"
        ):
            raise SemanticChoiceError("Charnel Serenade reanimate effect is malformed")
        candidates = _eligible_charnel_candidates(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No creature card in your graveyard to return.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Return a creature card from your graveyard to the battlefield "
                    "with a finality counter on it."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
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
        counter = str(effect.get("counter") or "finality")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "finality"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Charnel Serenade reanimate continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature card from your graveyard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Charnel Serenade reanimation choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()
        intent = CharnelSerenadeReanimateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Charnel Serenade"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = ["CharnelSerenadeReanimateChoiceHandler"]
