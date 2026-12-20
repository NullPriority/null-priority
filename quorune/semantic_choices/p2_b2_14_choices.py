"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-29`` (``p2-b2-14``).

1. ``MemoryWormDiscardChoiceHandler`` — Target player privately chooses a card in hand
   to discard (skipped if 0 cards, auto-discarded if 1 card), then draws a card, then
   puts a +1/+1 counter on Memory Worm if it is still on the battlefield.
2. ``MissyEndStepVillainousChoiceHandler`` — Each opponent in turn order sequentially
   faces a villainous choice (CR 701.55; Scryfall 2023-10-13): either each artifact
   creature Missy's controller controls deals 1 damage to that opponent, or Missy's
   controller draws a card and chaos ensues. The chosen action is executed immediately
   before the next opponent chooses.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_14_runtime import (
    MEMORY_WORM_DISCARD_HANDLER_ID,
    MEMORY_WORM_DISCARD_OP,
    MEMORY_WORM_RUNTIME_DEPS,
    MISSY_APPLY_OP,
    MISSY_END_STEP_HANDLER_ID,
    MISSY_END_STEP_OP,
    MISSY_END_STEP_RUNTIME_DEPS,
    MemoryWormDiscardDrawCounterIntent,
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


@dataclass(frozen=True, slots=True)
class MemoryWormDiscardChoiceHandler:
    operation: str = MEMORY_WORM_DISCARD_OP
    handler_id: str = MEMORY_WORM_DISCARD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("120.3a", "603.2", "608.2h", "701.9")
    capability_dependencies: tuple[str, ...] = MEMORY_WORM_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_14_version",
        "player",
        "counter",
        "_controller",
        "_target_player",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("MemoryWormDiscardDrawCounterIntent",)
    replay_fixture: str = "memory-worm"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_29",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = effect.get("_controller")
        target_player = effect.get("_target_player")
        counter = str(effect.get("counter") or "+1/+1")
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Memory Worm discard effect is missing controller")
        if type(target_player) is not str or target_player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Target player is no longer in the game."),
            )
        reason = str(context.default_reason or "Memory Worm")
        hand_rows = [
            row
            for row in context.query.objects(zones=("hand",), owner=target_player)
            if row.owner == target_player
        ]
        if len(hand_rows) == 0:
            intent = MemoryWormDiscardDrawCounterIntent(
                actor=controller,
                stack_ref=context.source.stack_ref if context.source else "",
                target_player=target_player,
                discard_ref=None,
                discard_expected_logical_object_id=None,
                source_object_id=source_oid if isinstance(source_oid, str) else None,
                source_logical_object_id=source_logical if isinstance(source_logical, str) else None,
                counter=counter,
                reason=reason,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No cards in hand to discard; drawing a card and adding counter.",
                    intents=(intent,),
                ),
            )
        if len(hand_rows) == 1:
            only = hand_rows[0]
            intent = MemoryWormDiscardDrawCounterIntent(
                actor=controller,
                stack_ref=context.source.stack_ref if context.source else "",
                target_player=target_player,
                discard_ref=only.ref,
                discard_expected_logical_object_id=only.logical_object_id,
                source_object_id=source_oid if isinstance(source_oid, str) else None,
                source_logical_object_id=source_logical if isinstance(source_logical, str) else None,
                counter=counter,
                reason=reason,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Only one card in hand to discard.",
                    intents=(intent,),
                ),
            )
        candidates = FrozenMap({row.ref: row.logical_object_id for row in hand_rows})
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Discard a card, then draw a card.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("hand",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                    owner_relation="actor",
                    controller_relation="actor",
                ),
                public_context=FrozenMap({"target_player": target_player}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "player": target_player,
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
        controller = effect.get("_controller")
        target_player = effect.get("_target_player")
        counter = str(effect.get("counter") or "+1/+1")
        candidates = effect.get("_candidates")
        if (
            type(controller) is not str
            or type(target_player) is not str
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Memory Worm continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one card from your hand to discard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal discard choice")
        expected_logical = candidates[ref]
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Memory Worm"
        )
        intent = MemoryWormDiscardDrawCounterIntent(
            actor=controller,
            stack_ref=continuation.stack_ref,
            target_player=target_player,
            discard_ref=ref,
            discard_expected_logical_object_id=expected_logical,
            source_object_id=source_oid if isinstance(source_oid, str) else None,
            source_logical_object_id=source_logical if isinstance(source_logical, str) else None,
            counter=counter,
            reason=reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class MissyEndStepVillainousChoiceHandler:
    operation: str = MISSY_END_STEP_OP
    handler_id: str = MISSY_END_STEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("311.7", "603.2", "701.55")
    capability_dependencies: tuple[str, ...] = MISSY_END_STEP_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_14_version",
        "player",
        "_controller",
        "_remaining_opponents",
        "_has_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MissyVillainousApplyHandler",)
    replay_fixture: str = "missy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_29",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = effect.get("_controller")
        current = effect.get("player")
        remaining = list(effect.get("_remaining_opponents") or ())
        has_opponents = bool(effect.get("_has_opponents", current != controller))
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missy villainous choice is missing controller")
        if not has_opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No opponents to face a villainous choice."),
            )
        # Skip departed opponents in turn order.
        while type(current) is str and (current not in context.query.active_seats or current == controller):
            if not remaining:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No active opponents remaining."),
                )
            current = remaining.pop(0)
        if type(current) is not str or current not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No active opponents remaining."),
            )
        # Per Scryfall 2023-10-13: Both options are ALWAYS legal, even if impossible.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Face a villainous choice — 'damage': Each artifact creature Missy's "
                    "controller controls deals 1 damage to you; 'draw_chaos': Missy's "
                    "controller draws a card and chaos ensues."
                ),
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=("damage", "draw_chaos"),
                ),
                public_context=FrozenMap({
                    "controller": controller,
                    "opponent": current,
                    "remaining_opponents": tuple(remaining),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "player": current,
                "_controller": controller,
                "_remaining_opponents": tuple(remaining),
                "_has_opponents": True,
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
        controller = effect.get("_controller")
        opponent = effect.get("player")
        remaining = list(effect.get("_remaining_opponents") or ())
        if type(controller) is not str or type(opponent) is not str:
            raise SemanticChoiceError("Missy villainous continuation is invalid")
        branch = response.get("choice")
        if branch not in ("damage", "draw_chaos"):
            raise SemanticChoiceError(
                f"Invalid villainous choice {branch!r}; expected 'damage' or 'draw_chaos'"
            )
        # CR 701.55 / Scryfall 2023-10-13: Perform THIS opponent's chosen action
        # immediately BEFORE the next opponent in turn order makes their choice.
        followups: list[FrozenMap] = [
            FrozenMap({
                "op": MISSY_APPLY_OP,
                "p2_b2_14_version": 1,
                "_controller": controller,
                "opponent": opponent,
                "branch": branch,
            })
        ]
        if remaining:
            followups.append(
                FrozenMap({
                    "op": MISSY_END_STEP_OP,
                    "p2_b2_14_version": 1,
                    "player": remaining[0],
                    "_controller": controller,
                    "_remaining_opponents": list(remaining[1:]),
                    "_has_opponents": True,
                })
            )
        return SemanticChoiceCompletion(prepend_effects=tuple(followups))


P2_B2_14_CHOICE_HANDLERS = (
    MemoryWormDiscardChoiceHandler(),
    MissyEndStepVillainousChoiceHandler(),
)

__all__ = [
    "MemoryWormDiscardChoiceHandler",
    "MissyEndStepVillainousChoiceHandler",
    "P2_B2_14_CHOICE_HANDLERS",
]
