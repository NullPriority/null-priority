"""Semantic choice handlers for Briarbridge Patrol and Burn from Within."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.clue_end_step_and_exile_burn import (
    BRIARBRIDGE_END_STEP_CAPABILITY,
    BRIARBRIDGE_END_STEP_HANDLER_ID,
    BRIARBRIDGE_END_STEP_OP,
    BRIARBRIDGE_INVESTIGATE_CAPABILITY,
    BRIARBRIDGE_INVESTIGATE_HANDLER_ID,
    BRIARBRIDGE_INVESTIGATE_OP,
    BRIARBRIDGE_PATROL_NAME,
    BURN_FROM_WITHIN_CAPABILITY,
    BURN_FROM_WITHIN_HANDLER_ID,
    BURN_FROM_WITHIN_NAME,
    BURN_FROM_WITHIN_OP,
    BriarbridgeEndStepPutCreatureIntent,
    BriarbridgeInvestigateIntent,
    BurnFromWithinIntent,
    briarbridge_end_step_condition_met,
    clues_sacrificed_this_turn,
    is_battle_card,
    is_creature_card,
    is_planeswalker_card,
    legal_burn_from_within_targets,
    legal_hand_creature_refs,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_selected_refs_895a3c83 as _extract_selected_refs,
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _infer_target_kind(host_or_query: Any, target_ref: str, target_seat: str) -> str:
    if target_seat and not target_ref:
        return "player"
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return ""
    if is_creature_card(host_or_query, card):
        return "creature"
    if is_planeswalker_card(host_or_query, card):
        return "planeswalker"
    if is_battle_card(host_or_query, card):
        return "battle"
    return ""


@dataclass(frozen=True)
class BriarbridgeInvestigateChoiceHandler:
    handler_id: str = BRIARBRIDGE_INVESTIGATE_HANDLER_ID
    operation: str = BRIARBRIDGE_INVESTIGATE_OP
    capability: str = BRIARBRIDGE_INVESTIGATE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 510.2", "CR 603.2", "CR 701.16a")
    capability_dependencies: tuple[str, ...] = (BRIARBRIDGE_INVESTIGATE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_damaged = effect.get("damaged_creature_refs") or ()
        damaged = tuple(str(r) for r in raw_damaged if isinstance(r, str) and r)
        batch_key = str(effect.get("batch_key") or "")
        is_combat_damage = bool(effect.get("is_combat_damage", True))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="briarbridge_patrol_investigate"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                BriarbridgeInvestigateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    damaged_creature_refs=damaged,
                    batch_key=batch_key,
                    is_combat_damage=is_combat_damage,
                    token_count=1,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        continuation: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{BRIARBRIDGE_PATROL_NAME} investigate trigger does not accept player selections"
        )


@dataclass(frozen=True)
class BriarbridgeEndStepChoiceHandler:
    handler_id: str = BRIARBRIDGE_END_STEP_HANDLER_ID
    operation: str = BRIARBRIDGE_END_STEP_OP
    capability: str = BRIARBRIDGE_END_STEP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 205.3g", "CR 513.1", "CR 603.4", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (BRIARBRIDGE_END_STEP_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        clues_count = clues_sacrificed_this_turn(host_or_query, controller)

        if not briarbridge_end_step_condition_met(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="briarbridge_clues_threshold_not_met"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BriarbridgeEndStepPutCreatureIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_card_ref="",
                        clues_sacrificed_count=clues_count,
                    ),
                ),
            )

        legal_refs = legal_hand_creature_refs(host_or_query, controller)
        if "selected_card_ref" in effect:
            explicit = str(effect.get("selected_card_ref") or "")
            if explicit and explicit not in legal_refs:
                raise SemanticChoiceError(
                    f"{BRIARBRIDGE_PATROL_NAME}: selected card {explicit!r} is not a creature card in hand"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="briarbridge_explicit_selection"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BriarbridgeEndStepPutCreatureIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_card_ref=explicit,
                        clues_sacrificed_count=clues_count,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="briarbridge_no_creature_in_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BriarbridgeEndStepPutCreatureIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_card_ref="",
                        clues_sacrificed_count=clues_count,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs
        continuation["clues_sacrificed_count"] = clues_count

        request = SemanticChoiceRequest(
            prompt=(
                f"{BRIARBRIDGE_PATROL_NAME}: You may put a creature card from your hand "
                "onto the battlefield."
            ),
            choice=ObjectChoice(
                field_name="selected_card_ref",
                legal_refs=legal_refs,
                zones=("hand",),
                minimum=0,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BRIARBRIDGE_PATROL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "clues_sacrificed_count": clues_count,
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
        continuation: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation.get("controller") or "")
        source_ref = str(continuation.get("source_ref") or "")
        clues_count = int(continuation.get("clues_sacrificed_count", 0) or 0)
        legal_refs = tuple(continuation.get("legal_refs") or ())
        selected = _extract_selected_refs(response, "selected_card_ref")
        if len(selected) > 1:
            raise SemanticChoiceError(
                f"{BRIARBRIDGE_PATROL_NAME}: may choose at most 1 creature card from hand"
            )
        chosen = selected[0] if selected else ""
        if chosen and chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{BRIARBRIDGE_PATROL_NAME}: selected card {chosen!r} is not legal"
            )
        return SemanticChoiceCompletion(
            intents=(
                BriarbridgeEndStepPutCreatureIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selected_card_ref=chosen,
                    clues_sacrificed_count=clues_count,
                ),
            ),
        )


@dataclass(frozen=True)
class BurnFromWithinChoiceHandler:
    handler_id: str = BURN_FROM_WITHIN_HANDLER_ID
    operation: str = BURN_FROM_WITHIN_OP
    capability: str = BURN_FROM_WITHIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 115.1a",
        "CR 120.3",
        "CR 613.1f",
        "CR 614.1a",
        "CR 700.4",
        "CR 702.12b",
    )
    capability_dependencies: tuple[str, ...] = (BURN_FROM_WITHIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        amount = int(effect.get("amount", effect.get("x_value", 0)) or 0)
        prevented = int(effect.get("prevented_amount", 0) or 0)
        target_ref = str(effect.get("target_ref") or "")
        target_seat = str(effect.get("target_seat") or "")
        target_kind = str(effect.get("target_kind") or "")

        if target_ref or target_seat:
            resolved_kind = target_kind or _infer_target_kind(
                host_or_query, target_ref, target_seat
            )
            if not resolved_kind:
                raise SemanticChoiceError(
                    f"{BURN_FROM_WITHIN_NAME}: invalid target ({target_ref or target_seat!r})"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="burn_from_within_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BurnFromWithinIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_kind=resolved_kind,
                        target_ref=target_ref,
                        target_seat=target_seat,
                        amount=amount,
                        prevented_amount=prevented,
                    ),
                ),
            )

        legal_obj_refs, legal_seats = legal_burn_from_within_targets(host_or_query)
        combined = tuple(sorted(set(legal_obj_refs) | {f"player:{s}" for s in legal_seats}))
        if not combined:
            raise SemanticChoiceError(f"{BURN_FROM_WITHIN_NAME}: no legal targets available")

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["amount"] = amount
        continuation["prevented_amount"] = prevented
        continuation["legal_refs"] = combined
        continuation["legal_obj_refs"] = legal_obj_refs
        continuation["legal_seats"] = legal_seats

        request = SemanticChoiceRequest(
            prompt=f"{BURN_FROM_WITHIN_NAME}: Choose any target for {amount} damage.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=combined,
                zones=("battlefield", "players"),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BURN_FROM_WITHIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "amount": amount,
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
        continuation: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation.get("controller") or "")
        source_ref = str(continuation.get("source_ref") or "")
        amount = int(continuation.get("amount", 0) or 0)
        prevented = int(continuation.get("prevented_amount", 0) or 0)
        legal_refs = set(continuation.get("legal_refs") or ())
        choice = _extract_single_ref(response, "target_ref")
        if choice not in legal_refs:
            raise SemanticChoiceError(
                f"{BURN_FROM_WITHIN_NAME}: target {choice!r} is not legal"
            )
        if choice.startswith("player:"):
            target_seat = choice.split("player:", 1)[1]
            target_ref = ""
            target_kind = "player"
        else:
            target_ref = choice
            target_seat = ""
            target_kind = _infer_target_kind(host_or_query, target_ref, "")
        return SemanticChoiceCompletion(
            intents=(
                BurnFromWithinIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_kind=target_kind,
                    target_ref=target_ref,
                    target_seat=target_seat,
                    amount=amount,
                    prevented_amount=prevented,
                ),
            ),
        )


CLUE_END_STEP_AND_EXILE_BURN_CHOICE_HANDLERS = (
    BriarbridgeInvestigateChoiceHandler(),
    BriarbridgeEndStepChoiceHandler(),
    BurnFromWithinChoiceHandler(),
)
