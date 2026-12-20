"""Semantic choice handlers for Rude Awakening (modal entwine choice between
untapping all lands you control, animating them into 2/2 creatures that are still
lands until end of turn, or both when entwined) and Skirk Drill Sergeant
(optional {2}{R} payment on Goblin death trigger).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.entwine_land_animation_and_goblin_death_flip import (
    RUDE_AWAKENING_CAPABILITY,
    RUDE_AWAKENING_ENTWINE_COST,
    RUDE_AWAKENING_HANDLER_ID,
    RUDE_AWAKENING_MODES,
    RUDE_AWAKENING_MODE_BOTH,
    RUDE_AWAKENING_NAME,
    RUDE_AWAKENING_OP,
    RudeAwakeningIntent,
    SKIRK_DRILL_SERGEANT_CAPABILITY,
    SKIRK_DRILL_SERGEANT_HANDLER_ID,
    SKIRK_DRILL_SERGEANT_MANA_COST,
    SKIRK_DRILL_SERGEANT_NAME,
    SKIRK_DRILL_SERGEANT_OP,
    SkirkDrillSergeantIntent,
    can_pay_two_red,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


@dataclass(frozen=True)
class RudeAwakeningChoiceHandler:
    handler_id: str = RUDE_AWAKENING_HANDLER_ID
    operation: str = RUDE_AWAKENING_OP
    capability: str = RUDE_AWAKENING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 302.6",
        "CR 514.2",
        "CR 611.2c",
        "CR 613.1d",
        "CR 613.4b",
        "CR 700.2a",
        "CR 701.21a",
        "CR 702.42a",
    )
    capability_dependencies: tuple[str, ...] = (RUDE_AWAKENING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        entwined = bool(effect.get("entwined", False))
        raw_turn = effect.get("turn_sequence")
        turn_seq = (
            int(raw_turn)
            if isinstance(raw_turn, int) and not isinstance(raw_turn, bool)
            else None
        )

        # Entwine chooses both modes automatically (CR 702.42a).
        if entwined:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rude_awakening_entwined_both"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RudeAwakeningIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=RUDE_AWAKENING_MODE_BOTH,
                        entwined=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if "mode" in effect and effect.get("mode") is not None:
            mode = str(effect.get("mode") or "").strip().casefold()
            if mode == RUDE_AWAKENING_MODE_BOTH:
                raise SemanticChoiceError(
                    f"{RUDE_AWAKENING_NAME}: cannot choose both modes without paying "
                    f"entwine cost {RUDE_AWAKENING_ENTWINE_COST}"
                )
            if mode not in RUDE_AWAKENING_MODES:
                raise SemanticChoiceError(
                    f"{RUDE_AWAKENING_NAME}: invalid mode {effect.get('mode')!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rude_awakening_explicit_mode"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RudeAwakeningIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=mode,
                        entwined=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        continuation = {
            "op": RUDE_AWAKENING_OP,
            "controller": controller,
            "source_ref": source_ref,
            "entwined": False,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{RUDE_AWAKENING_NAME}: Choose one — 'untap' (untap all lands you "
                f"control) or 'animate' (until end of turn, lands you control become "
                f"2/2 creatures that are still lands)."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=RUDE_AWAKENING_MODES,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "entwined": False,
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
        entwined = bool(continuation_effect.get("entwined", False))
        raw_turn = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(raw_turn)
            if isinstance(raw_turn, int) and not isinstance(raw_turn, bool)
            else None
        )
        chosen = _extract_str(response, "mode").strip().casefold()
        if chosen == RUDE_AWAKENING_MODE_BOTH and not entwined:
            raise SemanticChoiceError(
                f"{RUDE_AWAKENING_NAME}: cannot choose both modes without entwine"
            )
        if chosen not in RUDE_AWAKENING_MODES and not (
            entwined and chosen == RUDE_AWAKENING_MODE_BOTH
        ):
            raise SemanticChoiceError(
                f"{RUDE_AWAKENING_NAME}: illegal mode choice {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                RudeAwakeningIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=chosen,
                    entwined=entwined,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


@dataclass(frozen=True)
class SkirkDrillSergeantChoiceHandler:
    handler_id: str = SKIRK_DRILL_SERGEANT_HANDLER_ID
    operation: str = SKIRK_DRILL_SERGEANT_OP
    capability: str = SKIRK_DRILL_SERGEANT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 110.4a",
        "CR 118.12",
        "CR 404.2",
        "CR 603.10a",
        "CR 700.4",
        "CR 701.16a",
    )
    capability_dependencies: tuple[str, ...] = (SKIRK_DRILL_SERGEANT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        dying_ref = str(effect.get("dying_ref") or "")
        mana_already_paid = bool(effect.get("mana_already_paid", False))

        if "pay_cost" in effect and effect.get("pay_cost") is not None:
            raw_pay = effect.get("pay_cost")
            if not isinstance(raw_pay, bool):
                raise SemanticChoiceError(
                    f"{SKIRK_DRILL_SERGEANT_NAME}: pay_cost must be a bool, got {raw_pay!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="skirk_drill_sergeant_explicit_payment"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SkirkDrillSergeantIntent(
                        controller=controller,
                        source_ref=source_ref,
                        pay_cost=raw_pay,
                        mana_already_paid=mana_already_paid,
                        dying_ref=dying_ref,
                    ),
                ),
            )

        if not mana_already_paid and not can_pay_two_red(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="skirk_drill_sergeant_cannot_pay"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SkirkDrillSergeantIntent(
                        controller=controller,
                        source_ref=source_ref,
                        pay_cost=False,
                        mana_already_paid=False,
                        dying_ref=dying_ref,
                    ),
                ),
            )

        continuation = {
            "op": SKIRK_DRILL_SERGEANT_OP,
            "controller": controller,
            "source_ref": source_ref,
            "dying_ref": dying_ref,
            "mana_already_paid": mana_already_paid,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{SKIRK_DRILL_SERGEANT_NAME}: Pay {SKIRK_DRILL_SERGEANT_MANA_COST} to "
                f"reveal the top card of your library?"
            ),
            choice=ScalarChoice(
                field_name="pay_cost",
                legal_values=("yes", "no"),
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "dying_ref": dying_ref,
                    "mana_cost": SKIRK_DRILL_SERGEANT_MANA_COST,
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
        dying_ref = str(continuation_effect.get("dying_ref") or "")
        mana_already_paid = bool(continuation_effect.get("mana_already_paid", False))

        raw = response.get("pay_cost") if isinstance(response, Mapping) else response
        if isinstance(raw, bool):
            pay_cost = raw
        else:
            token = _extract_str(response, "pay_cost").strip().casefold()
            if token == "yes":
                pay_cost = True
            elif token == "no":
                pay_cost = False
            else:
                raise SemanticChoiceError(
                    f"{SKIRK_DRILL_SERGEANT_NAME}: illegal pay_cost choice {token!r}"
                )

        return SemanticChoiceCompletion(
            intents=(
                SkirkDrillSergeantIntent(
                    controller=controller,
                    source_ref=source_ref,
                    pay_cost=pay_cost,
                    mana_already_paid=mana_already_paid,
                    dying_ref=dying_ref,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS: tuple[Any, ...] = (
    RudeAwakeningChoiceHandler(),
    SkirkDrillSergeantChoiceHandler(),
)


def register_entwine_land_animation_and_goblin_death_flip_choices(
    registry: Any,
) -> None:
    """Register Rude Awakening and Skirk Drill Sergeant choice handlers."""
    for handler in ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS",
    "RudeAwakeningChoiceHandler",
    "SkirkDrillSergeantChoiceHandler",
    "register_entwine_land_animation_and_goblin_death_flip_choices",
)
