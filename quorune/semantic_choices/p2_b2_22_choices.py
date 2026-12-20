"""Stage B semantic choice handlers for P2 Bundle ``p2-b2-22`` (``p2-sb-42``).

1. ``SusanForemanPlanarChoiceHandler`` — controller-private look at top two planar deck
   cards, choose one for the bottom (the other goes on top), then planeswalk (CR 614.1a/614.5).
2. ``TeganBraveHeartChoiceHandler`` — choose target attacking historic creature to get
   +1/+1 and gain indestructible until end of turn (CR 508.3d / 608.2b / 700.6).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_22_runtime import (
    SUSAN_FOREMAN_CHOICE_HANDLER_ID,
    SUSAN_FOREMAN_NAME,
    SUSAN_FOREMAN_OP,
    SUSAN_FOREMAN_RUNTIME_DEPS,
    SusanForemanPlaneswalkIntent,
    TEGAN_JOVANKA_CHOICE_HANDLER_ID,
    TEGAN_JOVANKA_NAME,
    TEGAN_JOVANKA_OP,
    TEGAN_JOVANKA_RUNTIME_DEPS,
    TeganBraveHeartIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Susan Foreman — private look-top-two planar deck replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SusanForemanPlanarChoiceHandler:
    operation: str = SUSAN_FOREMAN_OP
    handler_id: str = SUSAN_FOREMAN_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("614.1a", "614.5", "614.7", "901.14", "901.15")
    capability_dependencies: tuple[str, ...] = SUSAN_FOREMAN_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_22_version",
        "player",
        "source_object_id",
        "source_ref",
        "applied_source_ids",
        "top_two",
    )
    private_data: tuple[str, ...] = ("top two planar deck cards",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("SusanForemanPlaneswalkIntent",)
    replay_fixture: str = "susan-foreman-planeswalk"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_42",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_top_two = effect.get("top_two")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_top_two, (list, tuple))
        ):
            raise SemanticChoiceError("Susan Foreman planeswalk effect is malformed")
        top_two = tuple(str(c) for c in raw_top_two if isinstance(c, str) and c)
        if len(top_two) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Fewer than two cards in planar deck to reorder before planeswalking.",
                ),
            )
        first, second = top_two[0], top_two[1]
        applied_ids = tuple(
            str(x) for x in (effect.get("applied_source_ids") or ()) if isinstance(x, str) and x
        )
        continuation = FrozenMap({
            "op": SUSAN_FOREMAN_OP,
            "p2_b2_22_version": 1,
            "player": player,
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_ref": str(effect.get("source_ref") or ""),
            "applied_source_ids": applied_ids,
            "top_two": (first, second),
        })
        # Note: DecisionGroup delivers payload only to payload_by_actor[player].
        # public_context intentionally omits plane names so nothing leaks outside actor view.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SUSAN_FOREMAN_NAME}: Choose one of the top two cards of your planar deck "
                    "to put on the bottom (the other stays on top), then planeswalk."
                ),
                choice=ScalarChoice("bottom_card", (first, second)),
                public_context=FrozenMap({
                    "operation": SUSAN_FOREMAN_OP,
                    "source_ref": str(effect.get("source_ref") or ""),
                    "count": 2,
                    "visibility": "actor_private",
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = str(effect["player"])
        raw_top_two = effect.get("top_two")
        if not isinstance(raw_top_two, (list, tuple)) or len(raw_top_two) != 2:
            raise SemanticChoiceError("Susan Foreman continuation missing top_two planar cards")
        top_two = (str(raw_top_two[0]), str(raw_top_two[1]))
        chosen_bottom = response.get("bottom_card")
        if type(chosen_bottom) is not str or chosen_bottom not in top_two:
            raise SemanticChoiceError("Choose one of the looked-at top two planar cards")
        applied_ids = tuple(
            str(x) for x in (effect.get("applied_source_ids") or ()) if isinstance(x, str) and x
        )
        intent = SusanForemanPlaneswalkIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("source_object_id") or ""),
            source_ref=str(effect.get("source_ref") or ""),
            top_two=top_two,
            chosen_bottom=chosen_bottom,
            applied_source_ids=applied_ids,
            reason=SUSAN_FOREMAN_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Tegan Jovanka — Brave Heart targeting choice (CR 508.3d / 700.6)
# ---------------------------------------------------------------------------

def _is_legal_tegan_row(row: Any, actor: str) -> bool:
    """Return True if ``row`` is a legal historic creature target (not shrouded/hexproof)."""
    if row is None or row.phased_out:
        return False
    types = {str(t).casefold() for t in row.types}
    subtypes = {str(s).casefold() for s in row.subtypes}
    supertypes = {str(s).casefold() for s in row.supertypes}
    keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
    if "creature" not in types:
        return False
    is_historic = (
        "artifact" in types
        or "legendary" in supertypes
        or "saga" in subtypes
    )
    if not is_historic:
        return False
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _eligible_tegan_candidates(
    query: Any,
    actor: str,
    attacker_refs: tuple[str, ...],
) -> FrozenMap:
    rows: dict[str, str] = {}
    for ref in attacker_refs:
        row = query.object(ref, zones=("battlefield",))
        if row is not None and _is_legal_tegan_row(row, actor):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class TeganBraveHeartChoiceHandler:
    operation: str = TEGAN_JOVANKA_OP
    handler_id: str = TEGAN_JOVANKA_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.3d", "603.2", "608.2b", "613.1f", "613.4c", "700.6", "702.12")
    capability_dependencies: tuple[str, ...] = TEGAN_JOVANKA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_22_version",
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
        "ContinuousEffect(Layer.ABILITY add Indestructible)",
        "ContinuousEffect(Layer.POWER_TOUGHNESS modify +1/+1)",
    )
    replay_fixture: str = "tegan-jovanka-brave-heart"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_42",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_refs = effect.get("attacker_refs")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Tegan Jovanka Brave Heart effect is malformed")
        attacker_refs = tuple(str(r) for r in raw_refs if type(r) is str and r)
        candidates = _eligible_tegan_candidates(context.query, player, attacker_refs)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No attacking historic creature to target with Brave Heart.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{TEGAN_JOVANKA_NAME}: Choose target attacking historic creature. "
                    "It gets +1/+1 and gains indestructible until end of turn."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
            ),
            continuation_effect=FrozenMap({
                "op": TEGAN_JOVANKA_OP,
                "p2_b2_22_version": 1,
                "player": player,
                "attacker_refs": attacker_refs,
                "_candidates": candidates,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = str(effect["player"])
        candidates = effect.get("_candidates")
        if not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Tegan Jovanka Brave Heart continuation missing candidates")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one attacking historic creature")
        target_ref = str(selected[0])
        expected_loid = candidates.get(target_ref)
        if not isinstance(expected_loid, str) or not expected_loid:
            raise SemanticChoiceError(f"Illegal Brave Heart target {target_ref!r}")
        intent = TeganBraveHeartIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=target_ref,
            expected_logical_object_id=expected_loid,
            reason=TEGAN_JOVANKA_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_22_CHOICE_HANDLERS: tuple[Any, ...] = (
    SusanForemanPlanarChoiceHandler(),
    TeganBraveHeartChoiceHandler(),
)

__all__ = [
    "P2_B2_22_CHOICE_HANDLERS",
    "SusanForemanPlanarChoiceHandler",
    "TeganBraveHeartChoiceHandler",
]
