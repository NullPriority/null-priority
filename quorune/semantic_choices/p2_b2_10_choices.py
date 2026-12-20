"""Stage B semantic choice handlers for ``p2-sb-25`` (``p2-b2-10``).

Covers:
1. Xolatoyac, the Smiling Flood — ``XolatoyacFloodChoiceHandler`` (choose target land)
2. Blink (chapters I, III) — ``BlinkShuffleInvestigateChoiceHandler`` (choose target creature)
3. Crisis of Conscience — ``CrisisOfConscienceModeChoiceHandler`` (choose one mode)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_10_runtime import (
    BLINK_CH13_HANDLER_ID,
    BLINK_CH13_OP,
    BLINK_CH13_RUNTIME_DEPS,
    BlinkShuffleInvestigateIntent,
    CRISIS_MODES,
    CRISIS_MODE_HANDLER_ID,
    CRISIS_MODE_OP,
    CRISIS_RUNTIME_DEPS,
    CrisisOfConscienceDestroyIntent,
    XOLATOYAC_FLOOD_HANDLER_ID,
    XOLATOYAC_FLOOD_OP,
    XOLATOYAC_FLOOD_RUNTIME_DEPS,
    XolatoyacFloodLandIntent,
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


def _has_type_row(row: Any, card_type: str) -> bool:
    return card_type.casefold() in {str(t).casefold() for t in row.types}


def _is_targetable_by(row: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _eligible_battlefield_targets(query: Any, actor: str, card_type: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or not _has_type_row(row, card_type) or not _is_targetable_by(row, actor):
            continue
        rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _reason(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None)
    return str(label) if isinstance(label, str) and label else default


@dataclass(frozen=True, slots=True)
class XolatoyacFloodChoiceHandler:
    operation: str = XOLATOYAC_FLOOD_OP
    handler_id: str = XOLATOYAC_FLOOD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "305.7", "603.2", "613.1d")
    capability_dependencies: tuple[str, ...] = XOLATOYAC_FLOOD_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_10_version",
        "player",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("CounterPlacementRequest(flood) + Layer 4 ContinuousEffect(Island)",)
    replay_fixture: str = "xolatoyac-the-smiling-flood"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_25",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "flood")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "flood"
        ):
            raise SemanticChoiceError("Xolatoyac flood land effect is malformed")
        candidates = _eligible_battlefield_targets(context.query, player, "land")
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal land target for flood counter."),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Put a flood counter on target land. That land is an Island in addition to its other types while it has a flood counter on it.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"counter": counter}),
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
        counter = str(effect.get("counter") or "flood")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "flood"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Xolatoyac flood land continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target land")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target land")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != expected_logical
            or not _has_type_row(row, "land")
            or not _is_targetable_by(row, player)
        ):
            return SemanticChoiceCompletion()
        intent = XolatoyacFloodLandIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=_reason(continuation, "Xolatoyac, the Smiling Flood"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class BlinkShuffleInvestigateChoiceHandler:
    operation: str = BLINK_CH13_OP
    handler_id: str = BLINK_CH13_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2b", "701.16a", "701.20a", "714.2b")
    capability_dependencies: tuple[str, ...] = BLINK_CH13_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_10_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("move_card(library) + shuffle_library(owner) + create_tokens(Clue, owner)",)
    replay_fixture: str = "blink-saga-chapters"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_25",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Blink chapter I/III effect is malformed")
        candidates = _eligible_battlefield_targets(context.query, player, "creature")
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal creature target to shuffle into its owner's library."),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose target creature. Its owner shuffles it into their library, then investigates.",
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
            raise SemanticChoiceError("Blink chapter I/III continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target creature")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target creature")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != expected_logical
            or not _has_type_row(row, "creature")
            or not _is_targetable_by(row, player)
        ):
            return SemanticChoiceCompletion()
        intent = BlinkShuffleInvestigateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=_reason(continuation, "Blink"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class CrisisOfConscienceModeChoiceHandler:
    operation: str = CRISIS_MODE_OP
    handler_id: str = CRISIS_MODE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("700.2", "701.8", "701.8b")
    capability_dependencies: tuple[str, ...] = CRISIS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_10_version",
        "player",
        "modes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("destroy_permanent_refs",)
    replay_fixture: str = "crisis-of-conscience"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_25",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Crisis of Conscience effect is malformed")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose one — Destroy all tokens; or destroy all nonland, nontoken permanents.",
                choice=ScalarChoice("mode", legal_values=CRISIS_MODES),
                public_context=FrozenMap({"modes": CRISIS_MODES}),
            ),
            continuation_effect=FrozenMap({
                "op": CRISIS_MODE_OP,
                "p2_b2_10_version": 1,
                "player": player,
                "modes": list(CRISIS_MODES),
            }),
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
            raise SemanticChoiceError("Crisis of Conscience continuation is invalid")
        mode = response.get("mode")
        if type(mode) is not str or mode not in CRISIS_MODES:
            raise SemanticChoiceError(f"Invalid Crisis of Conscience mode {mode!r}")
        intent = CrisisOfConscienceDestroyIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            mode=mode,
            reason=_reason(continuation, "Crisis of Conscience"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_10_CHOICE_HANDLERS = (
    XolatoyacFloodChoiceHandler(),
    BlinkShuffleInvestigateChoiceHandler(),
    CrisisOfConscienceModeChoiceHandler(),
)

__all__ = [
    "BlinkShuffleInvestigateChoiceHandler",
    "CrisisOfConscienceModeChoiceHandler",
    "P2_B2_10_CHOICE_HANDLERS",
    "XolatoyacFloodChoiceHandler",
]
