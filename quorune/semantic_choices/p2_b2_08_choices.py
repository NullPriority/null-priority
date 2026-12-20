"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-23`` (``p2-b2-08``).

Covers:
1. Clavileño, First of the Blessed — ``ClavilenoAttackChoiceHandler``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_08_runtime import (
    CLAVILENO_ATTACK_HANDLER_ID,
    CLAVILENO_ATTACK_OP,
    CLAVILENO_RUNTIME_DEPS,
    ClavilenoGrantIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _is_legal_clavileno_row(row: Any, actor: str) -> bool:
    """Return True if ``row`` is a legal target: Vampire that isn't a Demon (not shrouded/hexproof)."""
    if row is None or row.phased_out:
        return False
    types = {str(t).casefold() for t in row.types}
    subtypes = {str(s).casefold() for s in row.subtypes}
    keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
    if "creature" not in types:
        return False
    if "vampire" not in subtypes or "demon" in subtypes:
        return False
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _eligible_clavileno_candidates(
    query: Any,
    actor: str,
    attacker_refs: tuple[str, ...],
) -> FrozenMap:
    rows: dict[str, str] = {}
    for ref in attacker_refs:
        row = query.object(ref, zones=("battlefield",))
        if row is not None and _is_legal_clavileno_row(row, actor):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class ClavilenoAttackChoiceHandler:
    operation: str = CLAVILENO_ATTACK_OP
    handler_id: str = CLAVILENO_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.3d", "603.2", "613.1d", "613.1f")
    capability_dependencies: tuple[str, ...] = CLAVILENO_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_08_version",
        "player",
        "attacker_refs",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "ContinuousEffect(Layer.TYPE add Demon)",
        "ContinuousEffect(Layer.ABILITY add GrantedTriggeredAbilitySpec)",
    )
    replay_fixture: str = "clavileno-first-of-the-blessed"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_23",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_refs = effect.get("attacker_refs")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Clavileño attack effect is malformed")
        attacker_refs = tuple(str(r) for r in raw_refs if type(r) is str and r)
        candidates = _eligible_clavileno_candidates(context.query, player, attacker_refs)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No attacking Vampire that isn't a Demon to target.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose target attacking Vampire that isn't a Demon. "
                    "It becomes a Demon in addition to its other types and gains "
                    "\"When this creature dies, draw a card and create a tapped "
                    "4/3 white and black Vampire Demon creature token with flying.\""
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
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
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Clavileño attack continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one attacking Vampire that isn't a Demon")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(
                f"Card {ref!r} is not a legal Clavileño attacking Vampire target"
            )
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.logical_object_id != expected_logical
            or not _is_legal_clavileno_row(row, player)
        ):
            return SemanticChoiceCompletion()
        intent = ClavilenoGrantIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Clavileño, First of the Blessed"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = ["ClavilenoAttackChoiceHandler"]
