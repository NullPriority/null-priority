"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-256``
(``p2-b6-16``).

1. ``CuratorDiscoverAgainChoiceHandler`` — Once each turn when you discover N,
   discovers again for N and lets the controller cast the hit card without
   paying its mana cost or put it into their hand.
2. ``DeepfathomEchoExploreChoiceHandler`` — Resolves explore for Deepfathom
   Echo (auto-continuing for empty library or land-to-hand; prompting top vs
   graveyard for nonland) and prepends the optional copy choice step.
3. ``DeepfathomEchoCopyChoiceHandler`` — Optionally has Deepfathom Echo become
   a copy of another creature you control until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.general_effects_curator_deepfathom_runtime import (
    CURATOR_CAPABILITY,
    CURATOR_DECISION_CAST,
    CURATOR_DECISION_HAND,
    CURATOR_HANDLER_ID,
    CURATOR_NAME,
    CURATOR_OP,
    DEEPFATHOM_CAPABILITY,
    DEEPFATHOM_COPY_HANDLER_ID,
    DEEPFATHOM_COPY_OP,
    DEEPFATHOM_DECLINE,
    DEEPFATHOM_EXPLORE_HANDLER_ID,
    DEEPFATHOM_EXPLORE_OP,
    DEEPFATHOM_NAME,
    DEEPFATHOM_PLACEMENT_GRAVEYARD,
    DEEPFATHOM_PLACEMENT_HAND,
    DEEPFATHOM_PLACEMENT_NONE,
    DEEPFATHOM_PLACEMENT_TOP,
    CuratorDiscoverAgainIntent,
    DeepfathomEchoCopyIntent,
    DeepfathomEchoExploreIntent,
    _current_turn_sequence,
    _is_land,
    curator_can_trigger_this_turn,
    curator_source_key,
    extract_discover_value,
    legal_other_controlled_creatures,
    make_deepfathom_copy_effect,
    peek_top_library_card,
    scan_discover_library,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_scalar_str(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "decision", "placement", "copy_target_ref"):
            if key in response:
                return _extract_scalar_str(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported scalar response for {field_name}: {type(response).__name__}")


@dataclass(frozen=True)
class CuratorDiscoverAgainChoiceHandler:
    handler_id: str = CURATOR_HANDLER_ID
    operation: str = CURATOR_OP
    capability: str = CURATOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 701.55")
    capability_dependencies: tuple[str, ...] = (CURATOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_key = curator_source_key(item, effect)
        turn_seq = int(
            effect.get("turn_sequence")
            if isinstance(effect.get("turn_sequence"), int) and not isinstance(effect.get("turn_sequence"), bool)
            else _current_turn_sequence(host_or_query)
        )
        discover_value = extract_discover_value(item, effect)

        if not curator_can_trigger_this_turn(host_or_query, controller, source_key, turn_seq):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="once_per_turn_used"),
                continuation_effect=FrozenMap({}),
            )

        hit_ref, skipped_refs = scan_discover_library(host_or_query, controller, discover_value)
        if hit_ref is None:
            intent = CuratorDiscoverAgainIntent(
                controller=controller,
                source_ref=source_ref,
                source_key=source_key,
                discover_value=discover_value,
                decision="none",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_qualifying_card"),
                preparation_intents=(intent,),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{CURATOR_NAME}: Discover {discover_value} revealed {hit_ref}. Cast without paying its mana cost or put it into your hand?",
            choice=ScalarChoice(
                field_name="discover_decision",
                legal_values=(CURATOR_DECISION_CAST, CURATOR_DECISION_HAND),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CURATOR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_key": source_key,
                    "discover_value": discover_value,
                    "hit_ref": hit_ref,
                    "skipped_count": len(skipped_refs),
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_key": source_key,
                    "discover_value": discover_value,
                    "hit_ref": hit_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        decision = _extract_scalar_str(response, "discover_decision")
        if decision not in (CURATOR_DECISION_CAST, CURATOR_DECISION_HAND):
            raise SemanticChoiceError(f"Illegal discover decision: {decision!r}")
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "ref", "") or "")
        source_key = str(continuation.get("source_key") or source_ref)
        discover_value = max(0, int(continuation.get("discover_value", 0)))
        turn_seq = int(continuation.get("turn_sequence", _current_turn_sequence(host_or_query)))
        intent = CuratorDiscoverAgainIntent(
            controller=controller,
            source_ref=source_ref,
            source_key=source_key,
            discover_value=discover_value,
            decision=decision,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class DeepfathomEchoExploreChoiceHandler:
    handler_id: str = DEEPFATHOM_EXPLORE_HANDLER_ID
    operation: str = DEEPFATHOM_EXPLORE_OP
    capability: str = DEEPFATHOM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 507.1", "CR 701.44", "CR 707.2")
    capability_dependencies: tuple[str, ...] = (DEEPFATHOM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        turn_seq = int(
            effect.get("turn_sequence")
            if isinstance(effect.get("turn_sequence"), int) and not isinstance(effect.get("turn_sequence"), bool)
            else _current_turn_sequence(host_or_query)
        )
        copy_step = FrozenMap(
            make_deepfathom_copy_effect(controller, source_ref, source_object_id, turn_seq)
        )

        top_card = peek_top_library_card(host_or_query, controller)
        if top_card is None:
            intent = DeepfathomEchoExploreIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                placement=DEEPFATHOM_PLACEMENT_NONE,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library", prepend_effects=(copy_step,)),
                preparation_intents=(intent,),
                continuation_effect=FrozenMap({}),
            )

        if _is_land(host_or_query, top_card):
            intent = DeepfathomEchoExploreIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                placement=DEEPFATHOM_PLACEMENT_HAND,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="explored_land", prepend_effects=(copy_step,)),
                preparation_intents=(intent,),
                continuation_effect=FrozenMap({}),
            )

        revealed_ref = str(getattr(top_card, "ref", ""))
        request = SemanticChoiceRequest(
            prompt=f"{DEEPFATHOM_NAME}: Revealed nonland {revealed_ref}. Put it back on top of your library or into your graveyard?",
            choice=ScalarChoice(
                field_name="explore_placement",
                legal_values=(DEEPFATHOM_PLACEMENT_TOP, DEEPFATHOM_PLACEMENT_GRAVEYARD),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEEPFATHOM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "revealed_ref": revealed_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "revealed_ref": revealed_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        placement = _extract_scalar_str(response, "explore_placement")
        if placement not in (DEEPFATHOM_PLACEMENT_TOP, DEEPFATHOM_PLACEMENT_GRAVEYARD):
            raise SemanticChoiceError(f"Illegal explore placement: {placement!r}")
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            continuation.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        turn_seq = int(continuation.get("turn_sequence", _current_turn_sequence(host_or_query)))
        intent = DeepfathomEchoExploreIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            placement=placement,
            turn_sequence=turn_seq,
        )
        copy_step = FrozenMap(
            make_deepfathom_copy_effect(controller, source_ref, source_object_id, turn_seq)
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(copy_step,))


@dataclass(frozen=True)
class DeepfathomEchoCopyChoiceHandler:
    handler_id: str = DEEPFATHOM_COPY_HANDLER_ID
    operation: str = DEEPFATHOM_COPY_OP
    capability: str = DEEPFATHOM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 507.1", "CR 701.44", "CR 707.2")
    capability_dependencies: tuple[str, ...] = (DEEPFATHOM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        turn_seq = int(
            effect.get("turn_sequence")
            if isinstance(effect.get("turn_sequence"), int) and not isinstance(effect.get("turn_sequence"), bool)
            else _current_turn_sequence(host_or_query)
        )
        others = legal_other_controlled_creatures(
            host_or_query,
            controller,
            source_object_id or source_ref,
        )
        if not others:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_other_controlled_creature"),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{DEEPFATHOM_NAME}: You may have it become a copy of another creature you control until end of turn.",
            choice=ScalarChoice(
                field_name="copy_target_ref",
                legal_values=(DEEPFATHOM_DECLINE, *others),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEEPFATHOM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        target_ref = _extract_scalar_str(response, "copy_target_ref")
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            continuation.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        turn_seq = int(continuation.get("turn_sequence", _current_turn_sequence(host_or_query)))
        if target_ref != DEEPFATHOM_DECLINE:
            legal = legal_other_controlled_creatures(
                host_or_query,
                controller,
                source_object_id or source_ref,
            )
            if target_ref not in legal:
                raise SemanticChoiceError(f"Illegal copy target: {target_ref!r}")
        intent = DeepfathomEchoCopyIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            copy_target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B6_16_CHOICE_HANDLERS = (
    CuratorDiscoverAgainChoiceHandler(),
    DeepfathomEchoExploreChoiceHandler(),
    DeepfathomEchoCopyChoiceHandler(),
)
