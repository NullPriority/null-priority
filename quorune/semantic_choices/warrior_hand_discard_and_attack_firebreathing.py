"""Semantic choice handlers for Diplomacy of the Wastes (target opponent,
reveal hand, choose nonland card to discard, Warrior life-loss check) and
Dragonrage (attacking-creature mana and firebreathing grant).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.warrior_hand_discard_and_attack_firebreathing import (
    DIPLOMACY_OF_THE_WASTES_CAPABILITY,
    DIPLOMACY_OF_THE_WASTES_HANDLER_ID,
    DIPLOMACY_OF_THE_WASTES_NAME,
    DIPLOMACY_OF_THE_WASTES_OP,
    DRAGONRAGE_CAPABILITY,
    DRAGONRAGE_HANDLER_ID,
    DRAGONRAGE_NAME,
    DRAGONRAGE_OP,
    DiplomacyOfTheWastesIntent,
    DragonrageIntent,
    all_hand_refs_for,
    is_legal_target_opponent,
    legal_opponent_seats,
    nonland_hand_refs_for,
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
    shared_extract_single_ref_da9b516e as _extract_single_ref,
    shared_extract_str_01e289f5 as _extract_str,
)


# ---------------------------------------------------------------------------
# Diplomacy of the Wastes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DiplomacyOfTheWastesChoiceHandler:
    handler_id: str = DIPLOMACY_OF_THE_WASTES_HANDLER_ID
    operation: str = DIPLOMACY_OF_THE_WASTES_OP
    capability: str = DIPLOMACY_OF_THE_WASTES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 119.3",
        "CR 608.2b",
        "CR 701.8",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (DIPLOMACY_OF_THE_WASTES_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        # Step 1: pick target opponent if not already bound.
        if not target_player:
            opponents = legal_opponent_seats(host_or_query, controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="diplomacy_of_the_wastes_no_legal_opponent"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        DiplomacyOfTheWastesIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_player="",
                            chosen_card_ref="",
                            had_target=False,
                            target_illegal=True,
                        ),
                    ),
                )
            continuation = {
                "op": DIPLOMACY_OF_THE_WASTES_OP,
                "phase": "choose_opponent",
                "controller": controller,
                "source_ref": source_ref,
                "legal_opponents": opponents,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{DIPLOMACY_OF_THE_WASTES_NAME}: Choose target opponent to "
                    "reveal their hand."
                ),
                choice=ScalarChoice(
                    field_name="target_player",
                    legal_values=opponents,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "phase": "choose_opponent",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        # Target already bound: check legality as it resolves.
        if target_illegal or not is_legal_target_opponent(
            host_or_query, controller, target_player
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="diplomacy_of_the_wastes_target_illegal"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DiplomacyOfTheWastesIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        chosen_card_ref="",
                        had_target=had_target,
                        target_illegal=True,
                    ),
                ),
            )

        nonland_refs = nonland_hand_refs_for(host_or_query, target_player)
        revealed_refs = all_hand_refs_for(host_or_query, target_player)

        # Explicit discard card supplied (or explicit empty choice).
        if "chosen_card_ref" in effect or bool(effect.get("discard_explicit")):
            chosen_ref = str(effect.get("chosen_card_ref") or "")
            if chosen_ref and chosen_ref not in nonland_refs:
                raise SemanticChoiceError(
                    f"{DIPLOMACY_OF_THE_WASTES_NAME}: illegal discard ref {chosen_ref!r} "
                    f"(must be a nonland card in {target_player!r}'s hand)"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="diplomacy_of_the_wastes_explicit_choice"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DiplomacyOfTheWastesIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        chosen_card_ref=chosen_ref,
                        had_target=had_target,
                        target_illegal=False,
                    ),
                ),
            )

        # Empty hand or all-land hand: reveal still happens and Warrior check
        # still applies at resolution (Ruling 2014-11-24).
        if not nonland_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="diplomacy_of_the_wastes_no_nonland_card"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DiplomacyOfTheWastesIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        chosen_card_ref="",
                        had_target=had_target,
                        target_illegal=False,
                    ),
                ),
            )

        # Step 2: controller chooses a nonland card from the revealed hand.
        continuation = {
            "op": DIPLOMACY_OF_THE_WASTES_OP,
            "phase": "choose_nonland_card",
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "legal_refs": nonland_refs,
            "revealed_hand_refs": revealed_refs,
            "had_target": had_target,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{DIPLOMACY_OF_THE_WASTES_NAME}: Choose a nonland card from "
                f"{target_player}'s revealed hand to discard."
            ),
            choice=ObjectChoice(
                field_name="chosen_card_ref",
                legal_refs=nonland_refs,
                zones=("hand",),
                minimum=1,
                maximum=1,
                visibility="public",
                owner_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_player": target_player,
                    "phase": "choose_nonland_card",
                    "revealed_hand_refs": revealed_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        phase = str(continuation_effect.get("phase") or "choose_nonland_card")

        if phase == "choose_opponent":
            legal_opponents = tuple(
                str(s) for s in (continuation_effect.get("legal_opponents") or ()) if str(s)
            )
            chosen_seat = _extract_str(response, "target_player", "player", "value", "choice")
            if chosen_seat not in legal_opponents:
                raise SemanticChoiceError(
                    f"{DIPLOMACY_OF_THE_WASTES_NAME}: illegal target opponent {chosen_seat!r}"
                )
            nonland_refs = nonland_hand_refs_for(host_or_query, chosen_seat)
            if not nonland_refs:
                return SemanticChoiceCompletion(
                    intents=(
                        DiplomacyOfTheWastesIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_player=chosen_seat,
                            chosen_card_ref="",
                            had_target=True,
                            target_illegal=False,
                        ),
                    ),
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": DIPLOMACY_OF_THE_WASTES_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "target_player": chosen_seat,
                            "had_target": True,
                        }
                    ),
                ),
            )

        target_player = str(continuation_effect.get("target_player") or "")
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        had_target = bool(continuation_effect.get("had_target", True))
        chosen_ref = _extract_single_ref(response, "chosen_card_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{DIPLOMACY_OF_THE_WASTES_NAME}: illegal discard ref {chosen_ref!r} "
                f"(must be a nonland card in {target_player!r}'s hand)"
            )
        return SemanticChoiceCompletion(
            intents=(
                DiplomacyOfTheWastesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    chosen_card_ref=chosen_ref,
                    had_target=had_target,
                    target_illegal=False,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Dragonrage
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DragonrageChoiceHandler:
    handler_id: str = DRAGONRAGE_HANDLER_ID
    operation: str = DRAGONRAGE_OP
    capability: str = DRAGONRAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 106.4",
        "CR 508.1k",
        "CR 514.2",
        "CR 605.1a",
        "CR 611.2c",
        "CR 613.1f",
    )
    capability_dependencies: tuple[str, ...] = (DRAGONRAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        phase = str(effect.get("phase") or "")
        step = str(effect.get("step") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="dragonrage_no_choice_required"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                DragonrageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                    phase=phase,
                    step=step,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        return SemanticChoiceCompletion(
            intents=(
                DragonrageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                    phase=str(continuation_effect.get("phase") or ""),
                    step=str(continuation_effect.get("step") or ""),
                ),
            ),
        )


WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS: tuple[Any, ...] = (
    DiplomacyOfTheWastesChoiceHandler(),
    DragonrageChoiceHandler(),
)


def register_warrior_hand_discard_and_attack_firebreathing_choices(
    registry: Any,
) -> None:
    """Register Diplomacy of the Wastes and Dragonrage choice handlers."""
    for handler in WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "DiplomacyOfTheWastesChoiceHandler",
    "DragonrageChoiceHandler",
    "WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS",
    "register_warrior_hand_discard_and_attack_firebreathing_choices",
)
