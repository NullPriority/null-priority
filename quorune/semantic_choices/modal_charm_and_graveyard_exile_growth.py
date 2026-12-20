"""Semantic choice handlers for Mardu Charm (choose one modal instant) and
Rakshasa Vizier (batched graveyard-to-exile trigger).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.modal_charm_and_graveyard_exile_growth import (
    MARDU_CHARM_CAPABILITY,
    MARDU_CHARM_HANDLER_ID,
    MARDU_CHARM_MODES,
    MARDU_CHARM_MODE_DAMAGE,
    MARDU_CHARM_MODE_DISCARD,
    MARDU_CHARM_MODE_TOKENS,
    MARDU_CHARM_NAME,
    MARDU_CHARM_OP,
    MarduCharmIntent,
    RAKSHASA_VIZIER_CAPABILITY,
    RAKSHASA_VIZIER_HANDLER_ID,
    RAKSHASA_VIZIER_NAME,
    RAKSHASA_VIZIER_OP,
    RakshasaVizierIntent,
    all_hand_refs_for,
    is_creature_on_battlefield,
    is_legal_target_opponent,
    is_targetable_permanent,
    legal_opponent_seats,
    legal_target_creature_refs,
    noncreature_nonland_hand_refs_for,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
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


def _optional_turn_seq(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


# ---------------------------------------------------------------------------
# Mardu Charm
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarduCharmChoiceHandler:
    handler_id: str = MARDU_CHARM_HANDLER_ID
    operation: str = MARDU_CHARM_OP
    capability: str = MARDU_CHARM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 115.1a",
        "CR 120.3",
        "CR 514.2",
        "CR 608.2b",
        "CR 613.1f",
        "CR 700.2",
        "CR 701.7",
        "CR 701.9",
        "CR 701.20",
        "CR 702.7",
    )
    capability_dependencies: tuple[str, ...] = (MARDU_CHARM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        mode = str(effect.get("mode") or "")
        turn_seq = _optional_turn_seq(effect.get("turn_sequence"))
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        # Step 1: choose one of the three modes if not already bound.
        if not mode:
            continuation = {
                "op": MARDU_CHARM_OP,
                "phase": "choose_mode",
                "controller": controller,
                "source_ref": source_ref,
                "turn_sequence": turn_seq,
                "legal_modes": MARDU_CHARM_MODES,
            }
            request = SemanticChoiceRequest(
                prompt=f"{MARDU_CHARM_NAME}: Choose one mode.",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=MARDU_CHARM_MODES,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "phase": "choose_mode",
                        "legal_modes": MARDU_CHARM_MODES,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        if mode not in MARDU_CHARM_MODES:
            raise SemanticChoiceError(
                f"{MARDU_CHARM_NAME}: illegal mode {mode!r} (expected one of {MARDU_CHARM_MODES})"
            )

        # Mode 2: create two 1/1 white Warrior tokens with first strike until EOT.
        if mode == MARDU_CHARM_MODE_TOKENS:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="mardu_charm_warrior_tokens_no_choice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MarduCharmIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=MARDU_CHARM_MODE_TOKENS,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        # Mode 1: deal 4 damage to target creature.
        if mode == MARDU_CHARM_MODE_DAMAGE:
            target_ref = str(effect.get("target_ref") or "")
            if not target_ref:
                legal_creatures = legal_target_creature_refs(host_or_query, controller)
                if not legal_creatures:
                    return SemanticChoicePreparation(
                        request=None,
                        auto_continue=AutoContinue(
                            reason="mardu_charm_no_legal_creature"
                        ),
                        continuation_effect=FrozenMap({}),
                        preparation_intents=(
                            MarduCharmIntent(
                                controller=controller,
                                source_ref=source_ref,
                                mode=MARDU_CHARM_MODE_DAMAGE,
                                target_ref="",
                                had_target=False,
                                target_illegal=True,
                                turn_sequence=turn_seq,
                            ),
                        ),
                    )
                continuation = {
                    "op": MARDU_CHARM_OP,
                    "phase": "choose_creature",
                    "mode": MARDU_CHARM_MODE_DAMAGE,
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_refs": legal_creatures,
                    "turn_sequence": turn_seq,
                }
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{MARDU_CHARM_NAME}: Choose target creature to take 4 damage."
                    ),
                    choice=ObjectChoice(
                        field_name="target_ref",
                        legal_refs=legal_creatures,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "controller": controller,
                            "mode": MARDU_CHARM_MODE_DAMAGE,
                            "phase": "choose_creature",
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(continuation),
                    preparation_intents=(),
                )

            card = _card_by_ref(host_or_query, target_ref)
            legal = (
                not target_illegal
                and had_target
                and card is not None
                and is_creature_on_battlefield(host_or_query, card)
                and is_targetable_permanent(host_or_query, controller, card)
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "mardu_charm_damage_target_bound"
                        if legal
                        else "mardu_charm_damage_target_illegal"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MarduCharmIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=MARDU_CHARM_MODE_DAMAGE,
                        target_ref=target_ref,
                        had_target=had_target,
                        target_illegal=not legal,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        # Mode 3: target opponent reveals hand, controller chooses noncreature,
        # nonland card, opponent discards it.
        target_player = str(effect.get("target_player") or "")
        if not target_player:
            opponents = legal_opponent_seats(host_or_query, controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="mardu_charm_no_legal_opponent"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        MarduCharmIntent(
                            controller=controller,
                            source_ref=source_ref,
                            mode=MARDU_CHARM_MODE_DISCARD,
                            target_player="",
                            chosen_card_ref="",
                            had_target=False,
                            target_illegal=True,
                            turn_sequence=turn_seq,
                        ),
                    ),
                )
            continuation = {
                "op": MARDU_CHARM_OP,
                "phase": "choose_opponent",
                "mode": MARDU_CHARM_MODE_DISCARD,
                "controller": controller,
                "source_ref": source_ref,
                "legal_opponents": opponents,
                "turn_sequence": turn_seq,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{MARDU_CHARM_NAME}: Choose target opponent to reveal their hand."
                ),
                choice=ScalarChoice(
                    field_name="target_player",
                    legal_values=opponents,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "mode": MARDU_CHARM_MODE_DISCARD,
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

        if target_illegal or not is_legal_target_opponent(
            host_or_query, controller, target_player
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="mardu_charm_discard_target_illegal"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MarduCharmIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=MARDU_CHARM_MODE_DISCARD,
                        target_player=target_player,
                        chosen_card_ref="",
                        had_target=had_target,
                        target_illegal=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        legal_discard_refs = noncreature_nonland_hand_refs_for(
            host_or_query, target_player
        )
        revealed_refs = all_hand_refs_for(host_or_query, target_player)

        if "chosen_card_ref" in effect or bool(effect.get("discard_explicit")):
            chosen_ref = str(effect.get("chosen_card_ref") or "")
            if chosen_ref and chosen_ref not in legal_discard_refs:
                raise SemanticChoiceError(
                    f"{MARDU_CHARM_NAME}: illegal discard ref {chosen_ref!r} "
                    f"(must be a noncreature, nonland card in {target_player!r}'s hand)"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="mardu_charm_discard_explicit_choice"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MarduCharmIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=MARDU_CHARM_MODE_DISCARD,
                        target_player=target_player,
                        chosen_card_ref=chosen_ref,
                        had_target=had_target,
                        target_illegal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if not legal_discard_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="mardu_charm_no_noncreature_nonland_card"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MarduCharmIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=MARDU_CHARM_MODE_DISCARD,
                        target_player=target_player,
                        chosen_card_ref="",
                        had_target=had_target,
                        target_illegal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        continuation = {
            "op": MARDU_CHARM_OP,
            "phase": "choose_noncreature_nonland_card",
            "mode": MARDU_CHARM_MODE_DISCARD,
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "legal_refs": legal_discard_refs,
            "revealed_hand_refs": revealed_refs,
            "had_target": had_target,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{MARDU_CHARM_NAME}: Choose a noncreature, nonland card from "
                f"{target_player}'s revealed hand to discard."
            ),
            choice=ObjectChoice(
                field_name="chosen_card_ref",
                legal_refs=legal_discard_refs,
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
                    "mode": MARDU_CHARM_MODE_DISCARD,
                    "phase": "choose_noncreature_nonland_card",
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
        phase = str(continuation_effect.get("phase") or "")
        turn_seq = _optional_turn_seq(continuation_effect.get("turn_sequence"))

        if phase == "choose_mode":
            chosen_mode = _extract_str(response, "mode", "value", "choice")
            if chosen_mode not in MARDU_CHARM_MODES:
                raise SemanticChoiceError(
                    f"{MARDU_CHARM_NAME}: illegal mode {chosen_mode!r}"
                )
            if chosen_mode == MARDU_CHARM_MODE_TOKENS:
                return SemanticChoiceCompletion(
                    intents=(
                        MarduCharmIntent(
                            controller=controller,
                            source_ref=source_ref,
                            mode=MARDU_CHARM_MODE_TOKENS,
                            turn_sequence=turn_seq,
                        ),
                    ),
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": MARDU_CHARM_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "mode": chosen_mode,
                            "turn_sequence": turn_seq,
                        }
                    ),
                ),
            )

        if phase == "choose_creature":
            legal_refs = tuple(
                str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
            )
            chosen_ref = _extract_single_ref(response, "target_ref")
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{MARDU_CHARM_NAME}: illegal creature target {chosen_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    MarduCharmIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=MARDU_CHARM_MODE_DAMAGE,
                        target_ref=chosen_ref,
                        had_target=True,
                        target_illegal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if phase == "choose_opponent":
            legal_opponents = tuple(
                str(s)
                for s in (continuation_effect.get("legal_opponents") or ())
                if str(s)
            )
            chosen_seat = _extract_str(
                response, "target_player", "player", "value", "choice"
            )
            if chosen_seat not in legal_opponents:
                raise SemanticChoiceError(
                    f"{MARDU_CHARM_NAME}: illegal target opponent {chosen_seat!r}"
                )
            legal_discard_refs = noncreature_nonland_hand_refs_for(
                host_or_query, chosen_seat
            )
            if not legal_discard_refs:
                return SemanticChoiceCompletion(
                    intents=(
                        MarduCharmIntent(
                            controller=controller,
                            source_ref=source_ref,
                            mode=MARDU_CHARM_MODE_DISCARD,
                            target_player=chosen_seat,
                            chosen_card_ref="",
                            had_target=True,
                            target_illegal=False,
                            turn_sequence=turn_seq,
                        ),
                    ),
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": MARDU_CHARM_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "mode": MARDU_CHARM_MODE_DISCARD,
                            "target_player": chosen_seat,
                            "had_target": True,
                            "turn_sequence": turn_seq,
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
                f"{MARDU_CHARM_NAME}: illegal discard ref {chosen_ref!r} "
                f"(must be a noncreature, nonland card in {target_player!r}'s hand)"
            )
        return SemanticChoiceCompletion(
            intents=(
                MarduCharmIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=MARDU_CHARM_MODE_DISCARD,
                    target_player=target_player,
                    chosen_card_ref=chosen_ref,
                    had_target=had_target,
                    target_illegal=False,
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Rakshasa Vizier
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RakshasaVizierChoiceHandler:
    handler_id: str = RAKSHASA_VIZIER_HANDLER_ID
    operation: str = RAKSHASA_VIZIER_OP
    capability: str = RAKSHASA_VIZIER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 406.2",
        "CR 603.2",
        "CR 603.2c",
        "CR 614.1a",
        "CR 701.13",
        "CR 702.66",
    )
    capability_dependencies: tuple[str, ...] = (RAKSHASA_VIZIER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        graveyard_owner = str(effect.get("graveyard_owner") or controller)
        exiled_refs = tuple(str(r) for r in (effect.get("exiled_refs") or ()) if str(r))
        origin_zone = str(effect.get("origin_zone") or "graveyard")
        is_replacement = bool(effect.get("is_replacement", False))
        cause = str(effect.get("cause") or "")
        turn_seq = _optional_turn_seq(effect.get("turn_sequence"))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="rakshasa_vizier_no_choice_required"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                RakshasaVizierIntent(
                    controller=controller,
                    source_ref=source_ref,
                    graveyard_owner=graveyard_owner,
                    exiled_refs=exiled_refs,
                    origin_zone=origin_zone,
                    is_replacement=is_replacement,
                    cause=cause,
                    turn_sequence=turn_seq,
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
        graveyard_owner = str(continuation_effect.get("graveyard_owner") or controller)
        exiled_refs = tuple(
            str(r) for r in (continuation_effect.get("exiled_refs") or ()) if str(r)
        )
        return SemanticChoiceCompletion(
            intents=(
                RakshasaVizierIntent(
                    controller=controller,
                    source_ref=source_ref,
                    graveyard_owner=graveyard_owner,
                    exiled_refs=exiled_refs,
                    origin_zone=str(continuation_effect.get("origin_zone") or "graveyard"),
                    is_replacement=bool(continuation_effect.get("is_replacement", False)),
                    cause=str(continuation_effect.get("cause") or ""),
                    turn_sequence=_optional_turn_seq(
                        continuation_effect.get("turn_sequence")
                    ),
                ),
            ),
        )


MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS: tuple[Any, ...] = (
    MarduCharmChoiceHandler(),
    RakshasaVizierChoiceHandler(),
)


def register_modal_charm_and_graveyard_exile_growth_choices(registry: Any) -> None:
    """Register Mardu Charm and Rakshasa Vizier choice handlers."""
    for handler in MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS",
    "MarduCharmChoiceHandler",
    "RakshasaVizierChoiceHandler",
    "register_modal_charm_and_graveyard_exile_growth_choices",
)
