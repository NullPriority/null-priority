"""Semantic choice handlers for Enshrouding Mist and Nightsnare."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_shield_renown_and_hand_discard import (
    ENSHROUDING_MIST_CAPABILITY,
    ENSHROUDING_MIST_HANDLER_ID,
    ENSHROUDING_MIST_NAME,
    ENSHROUDING_MIST_OP,
    ENSHROUDING_MIST_POWER_BONUS,
    ENSHROUDING_MIST_TOUGHNESS_BONUS,
    NIGHTSNARE_CAPABILITY,
    NIGHTSNARE_CHOOSE_NONLAND_HANDLER_ID,
    NIGHTSNARE_CHOOSE_NONLAND_OP,
    NIGHTSNARE_FALLBACK_DISCARD_COUNT,
    NIGHTSNARE_NAME,
    NIGHTSNARE_OPPONENT_DISCARD_TWO_HANDLER_ID,
    NIGHTSNARE_OPPONENT_DISCARD_TWO_OP,
    NIGHTSNARE_TARGET_HANDLER_ID,
    NIGHTSNARE_TARGET_OP,
    EnshroudingMistIntent,
    NightsnareIntent,
    hand_card_refs,
    legal_creature_target_refs,
    legal_opponent_seats,
    nonland_hand_card_refs,
    reveal_hand_snapshot,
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
from .semantic_choice_helpers_01 import (
    shared_extract_selected_refs_0afef171 as _extract_selected_refs,
    shared_extract_str_01e289f5 as _extract_str,
)


def _resolve_controller(effect: Mapping[str, Any], item: Any) -> str:
    raw = str(effect.get("controller") or getattr(item, "controller", "") or "")
    if raw == "$controller":
        return str(getattr(item, "controller", "") or "")
    return raw


def _resolve_source_ref(effect: Mapping[str, Any], item: Any) -> str:
    return str(effect.get("source_ref") or getattr(item, "ref", "") or "")


@dataclass(frozen=True)
class EnshroudingMistChoiceHandler:
    """Choose target creature for +1/+1, damage prevention this turn, and renown untap."""

    handler_id: str = ENSHROUDING_MIST_HANDLER_ID
    operation: str = ENSHROUDING_MIST_OP
    capability: str = ENSHROUDING_MIST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 514.2",
        "CR 608.2b",
        "CR 613.4c",
        "CR 615.1",
        "CR 615.7",
        "CR 702.112a",
        "CR 702.112b",
    )
    capability_dependencies: tuple[str, ...] = (ENSHROUDING_MIST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        explicit = str(effect.get("target_ref") or "")
        if explicit:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="enshrouding_mist_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    EnshroudingMistIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=explicit,
                        power_bonus=ENSHROUDING_MIST_POWER_BONUS,
                        toughness_bonus=ENSHROUDING_MIST_TOUGHNESS_BONUS,
                    ),
                ),
            )

        legal_refs = legal_creature_target_refs(
            host_or_query,
            controller=controller,
            source_ref=source_ref,
        )
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="enshrouding_mist_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    EnshroudingMistIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{ENSHROUDING_MIST_NAME}: Choose target creature to get +1/+1 until end of turn, "
                "prevent all damage dealt to it this turn, and untap it if it's renowned."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ENSHROUDING_MIST_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        legal_refs = set(
            effect.get("legal_refs")
            or legal_creature_target_refs(
                host_or_query,
                controller=controller,
                source_ref=source_ref,
            )
        )
        chosen = _extract_selected_refs(response, "target_ref")
        if len(chosen) != 1:
            raise SemanticChoiceError(
                f"{ENSHROUDING_MIST_NAME} requires exactly 1 target creature, got {len(chosen)}"
            )
        target_ref = chosen[0]
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{ENSHROUDING_MIST_NAME} illegal target creature selection: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                EnshroudingMistIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    power_bonus=ENSHROUDING_MIST_POWER_BONUS,
                    toughness_bonus=ENSHROUDING_MIST_TOUGHNESS_BONUS,
                ),
            ),
        )


@dataclass(frozen=True)
class NightsnareTargetChoiceHandler:
    """Step 1 for Nightsnare: choose target opponent."""

    handler_id: str = NIGHTSNARE_TARGET_HANDLER_ID
    operation: str = NIGHTSNARE_TARGET_OP
    capability: str = NIGHTSNARE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (NIGHTSNARE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        explicit_opponent = str(effect.get("target_opponent") or "")
        explicit_nonland = str(effect.get("chosen_nonland_ref") or "")
        explicit_discards = effect.get("opponent_discard_refs")

        if explicit_opponent:
            if explicit_nonland or isinstance(explicit_discards, (list, tuple)):
                discards = (
                    tuple(str(r) for r in explicit_discards if r)
                    if isinstance(explicit_discards, (list, tuple))
                    else ()
                )
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="nightsnare_explicit_resolution"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        NightsnareIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_opponent=explicit_opponent,
                            chosen_nonland_ref=explicit_nonland,
                            opponent_discard_refs=discards,
                            mode="controller_picked" if explicit_nonland else "opponent_discarded",
                        ),
                    ),
                )
            return NightsnareChooseNonlandChoiceHandler().prepare(
                host_or_query,
                item,
                {
                    "op": NIGHTSNARE_CHOOSE_NONLAND_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_opponent": explicit_opponent,
                },
            )

        opponents = legal_opponent_seats(host_or_query, controller)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="nightsnare_no_legal_opponents"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    NightsnareIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_opponent="",
                        mode="fizzled",
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_opponents"] = opponents

        request = SemanticChoiceRequest(
            prompt=f"{NIGHTSNARE_NAME}: Choose target opponent to reveal their hand.",
            choice=ScalarChoice(
                field_name="target_opponent",
                legal_values=opponents,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIGHTSNARE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        opponents = set(effect.get("legal_opponents") or legal_opponent_seats(host_or_query, controller))
        target_opponent = _extract_str(response, "target_opponent", "target_player", "player", "value")
        if not target_opponent or target_opponent not in opponents:
            raise SemanticChoiceError(
                f"{NIGHTSNARE_NAME} illegal target opponent: {target_opponent!r}"
            )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": NIGHTSNARE_CHOOSE_NONLAND_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_opponent": target_opponent,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class NightsnareChooseNonlandChoiceHandler:
    """Step 2 for Nightsnare: controller may choose 1 nonland card from target opponent's revealed hand."""

    handler_id: str = NIGHTSNARE_CHOOSE_NONLAND_HANDLER_ID
    operation: str = NIGHTSNARE_CHOOSE_NONLAND_OP
    capability: str = NIGHTSNARE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 701.9a",
        "CR 701.9b",
        "CR 701.16a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (NIGHTSNARE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        target_opponent = str(effect.get("target_opponent") or "")
        opponents = set(legal_opponent_seats(host_or_query, controller))
        if not target_opponent or target_opponent not in opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="nightsnare_target_illegal_on_reveal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    NightsnareIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_opponent=target_opponent,
                        mode="fizzled",
                    ),
                ),
            )

        revealed = reveal_hand_snapshot(host_or_query, target_opponent)
        all_hand_refs = hand_card_refs(host_or_query, target_opponent)
        nonland_refs = nonland_hand_card_refs(host_or_query, target_opponent)

        # If hand is empty, nothing can be chosen or discarded.
        if not all_hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="nightsnare_empty_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    NightsnareIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_opponent=target_opponent,
                        opponent_discard_refs=(),
                        mode="opponent_discarded",
                    ),
                ),
            )

        # If there are no nonland cards in the revealed hand, the controller cannot choose one,
        # so the opponent discards up to two cards (choosing if more than 2).
        if not nonland_refs:
            if len(all_hand_refs) <= NIGHTSNARE_FALLBACK_DISCARD_COUNT:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="nightsnare_all_lands_discard_all"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        NightsnareIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_opponent=target_opponent,
                            opponent_discard_refs=all_hand_refs,
                            mode="opponent_discarded",
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="nightsnare_all_lands_opponent_chooses_two",
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": NIGHTSNARE_OPPONENT_DISCARD_TWO_OP,
                                "controller": controller,
                                "source_ref": source_ref,
                                "target_opponent": target_opponent,
                            }
                        ),
                    ),
                ),
                continuation_effect=FrozenMap({}),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_opponent"] = target_opponent
        continuation["nonland_refs"] = nonland_refs
        continuation["hand_refs"] = all_hand_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{NIGHTSNARE_NAME}: {target_opponent} revealed their hand. "
                "You may choose a nonland card for them to discard (skip to make them discard 2 cards)."
            ),
            choice=ObjectChoice(
                field_name="chosen_nonland_ref",
                legal_refs=nonland_refs,
                zones=("hand",),
                minimum=0,
                maximum=1,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIGHTSNARE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_opponent": target_opponent,
                    "revealed_hand": tuple(FrozenMap(entry) for entry in revealed),
                    "deciding_player": controller,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        target_opponent = str(effect.get("target_opponent") or "")
        nonland_refs = set(
            effect.get("nonland_refs") or nonland_hand_card_refs(host_or_query, target_opponent)
        )
        all_hand_refs = tuple(
            effect.get("hand_refs") or hand_card_refs(host_or_query, target_opponent)
        )

        chosen = _extract_selected_refs(response, "chosen_nonland_ref")
        if len(chosen) > 1:
            raise SemanticChoiceError(
                f"{NIGHTSNARE_NAME} allows choosing at most 1 nonland card, got {len(chosen)}"
            )
        if chosen:
            picked = chosen[0]
            if picked not in nonland_refs:
                raise SemanticChoiceError(
                    f"{NIGHTSNARE_NAME} choice must be a nonland card from {target_opponent}'s hand: {picked!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    NightsnareIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_opponent=target_opponent,
                        chosen_nonland_ref=picked,
                        mode="controller_picked",
                    ),
                ),
            )

        # Controller declined: target opponent discards two cards (all if <= 2 in hand).
        if len(all_hand_refs) <= NIGHTSNARE_FALLBACK_DISCARD_COUNT:
            return SemanticChoiceCompletion(
                intents=(
                    NightsnareIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_opponent=target_opponent,
                        opponent_discard_refs=all_hand_refs,
                        mode="opponent_discarded",
                    ),
                ),
            )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": NIGHTSNARE_OPPONENT_DISCARD_TWO_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_opponent": target_opponent,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class NightsnareOpponentDiscardTwoChoiceHandler:
    """Step 3 for Nightsnare: target opponent chooses two cards to discard."""

    handler_id: str = NIGHTSNARE_OPPONENT_DISCARD_TWO_HANDLER_ID
    operation: str = NIGHTSNARE_OPPONENT_DISCARD_TWO_OP
    capability: str = NIGHTSNARE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 701.9a",
        "CR 701.9b",
    )
    capability_dependencies: tuple[str, ...] = (NIGHTSNARE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        target_opponent = str(effect.get("target_opponent") or "")
        all_hand_refs = hand_card_refs(host_or_query, target_opponent)

        if len(all_hand_refs) <= NIGHTSNARE_FALLBACK_DISCARD_COUNT:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="nightsnare_opponent_discard_remaining"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    NightsnareIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_opponent=target_opponent,
                        opponent_discard_refs=all_hand_refs,
                        mode="opponent_discarded",
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_opponent"] = target_opponent
        continuation["hand_refs"] = all_hand_refs

        request = SemanticChoiceRequest(
            prompt=f"{NIGHTSNARE_NAME}: {target_opponent}, choose two cards from your hand to discard.",
            choice=ObjectChoice(
                field_name="opponent_discard_refs",
                legal_refs=all_hand_refs,
                zones=("hand",),
                minimum=NIGHTSNARE_FALLBACK_DISCARD_COUNT,
                maximum=NIGHTSNARE_FALLBACK_DISCARD_COUNT,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIGHTSNARE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_opponent": target_opponent,
                    "actor": target_opponent,
                    "deciding_player": target_opponent,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        target_opponent = str(effect.get("target_opponent") or "")
        all_hand_refs = set(
            effect.get("hand_refs") or hand_card_refs(host_or_query, target_opponent)
        )
        chosen = _extract_selected_refs(response, "opponent_discard_refs")
        if len(chosen) != NIGHTSNARE_FALLBACK_DISCARD_COUNT:
            raise SemanticChoiceError(
                f"{NIGHTSNARE_NAME} requires {target_opponent} to discard exactly "
                f"{NIGHTSNARE_FALLBACK_DISCARD_COUNT} cards, got {len(chosen)}"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(
                f"{NIGHTSNARE_NAME} discard selections must be distinct"
            )
        if any(ref not in all_hand_refs for ref in chosen):
            raise SemanticChoiceError(
                f"{NIGHTSNARE_NAME} illegal discard selection for {target_opponent}: {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                NightsnareIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_opponent=target_opponent,
                    opponent_discard_refs=chosen,
                    mode="opponent_discarded",
                ),
            ),
        )


DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS = (
    EnshroudingMistChoiceHandler(),
    NightsnareTargetChoiceHandler(),
    NightsnareChooseNonlandChoiceHandler(),
    NightsnareOpponentDiscardTwoChoiceHandler(),
)

__all__ = [
    "DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS",
    "EnshroudingMistChoiceHandler",
    "NightsnareChooseNonlandChoiceHandler",
    "NightsnareOpponentDiscardTwoChoiceHandler",
    "NightsnareTargetChoiceHandler",
]
