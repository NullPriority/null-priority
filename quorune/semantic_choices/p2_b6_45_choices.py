"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-285``
(``p2-b6-45``).

1. ``FeastOnTheFallenChoiceHandler`` — At the beginning of each upkeep, if an
   opponent lost life last turn, puts a +1/+1 counter on target creature you
   control.
2. ``RampagingGrowthChoiceHandler`` — Searches controller's library for an
   optional basic land card (fail-to-find supported), puts it onto the
   battlefield untapped, deterministically shuffles, and animates that land
   until end of turn into a 4/3 Insect creature with reach and haste while
   remaining a land.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_combat_triggers_09_runtime import (
    FEAST_ON_THE_FALLEN_CAPABILITY,
    FEAST_ON_THE_FALLEN_HANDLER_ID,
    FEAST_ON_THE_FALLEN_NAME,
    FEAST_ON_THE_FALLEN_OP,
    RAMPAGING_GROWTH_CAPABILITY,
    RAMPAGING_GROWTH_HANDLER_ID,
    RAMPAGING_GROWTH_NAME,
    RAMPAGING_GROWTH_OP,
    RAMPAGING_OPTION_DECLINE,
    FeastOnTheFallenIntent,
    RampagingGrowthIntent,
    _current_turn_sequence,
    legal_basic_lands_in_library,
    legal_own_creatures,
    opponent_lost_life_last_turn,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "land_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class FeastOnTheFallenChoiceHandler:
    handler_id: str = FEAST_ON_THE_FALLEN_HANDLER_ID
    operation: str = FEAST_ON_THE_FALLEN_OP
    capability: str = FEAST_ON_THE_FALLEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 603.4", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (FEAST_ON_THE_FALLEN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        last_turn_raw = effect.get("last_turn_sequence")
        last_turn_seq = (
            last_turn_raw
            if isinstance(last_turn_raw, int) and not isinstance(last_turn_raw, bool)
            else _current_turn_sequence(host_or_query) - 1
        )
        if not opponent_lost_life_last_turn(
            host_or_query,
            controller,
            last_turn_sequence=last_turn_seq,
            effect=effect,
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_opponent_lost_life_last_turn"),
                continuation_effect=FrozenMap({}),
            )
        own_refs = legal_own_creatures(host_or_query, controller)
        if not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_you_control"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FEAST_ON_THE_FALLEN_NAME}: Choose target creature you control to receive a +1/+1 counter.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(own_refs)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FEAST_ON_THE_FALLEN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "last_turn_sequence": last_turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        cur_turn = _current_turn_sequence(host_or_query)
        last_turn_raw = effect.get("last_turn_sequence")
        last_turn_seq = (
            last_turn_raw
            if isinstance(last_turn_raw, int) and not isinstance(last_turn_raw, bool)
            else cur_turn - 1
        )
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_own_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {FEAST_ON_THE_FALLEN_NAME}: {target_ref}"
            )
        intent = FeastOnTheFallenIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=cur_turn,
            last_turn_sequence=last_turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class RampagingGrowthChoiceHandler:
    handler_id: str = RAMPAGING_GROWTH_HANDLER_ID
    operation: str = RAMPAGING_GROWTH_OP
    capability: str = RAMPAGING_GROWTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 205.4",
        "CR 514.2",
        "CR 613.1",
        "CR 701.19",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (RAMPAGING_GROWTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        basic_refs = legal_basic_lands_in_library(host_or_query, controller)
        # Hidden-info rule: do NOT place unchosen library refs or counts in public_context.
        # Always offer decline so fail-to-find and empty-library searches still shuffle.
        request = SemanticChoiceRequest(
            prompt=f"{RAMPAGING_GROWTH_NAME}: Search your library for a basic land card (or decline).",
            choice=ScalarChoice(
                field_name="land_ref",
                legal_values=(RAMPAGING_OPTION_DECLINE, *basic_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RAMPAGING_GROWTH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        cur_turn = _current_turn_sequence(host_or_query)
        raw_choice = _extract_single_ref(response, "land_ref")
        if raw_choice == RAMPAGING_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    RampagingGrowthIntent(
                        controller=controller,
                        source_ref=source_ref,
                        land_ref="",
                        turn_sequence=cur_turn,
                    ),
                )
            )
        legal = set(legal_basic_lands_in_library(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(
                f"Illegal basic land choice for {RAMPAGING_GROWTH_NAME}: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                RampagingGrowthIntent(
                    controller=controller,
                    source_ref=source_ref,
                    land_ref=raw_choice,
                    turn_sequence=cur_turn,
                ),
            )
        )


P2_B6_45_CHOICE_HANDLERS: tuple[Any, ...] = (
    FeastOnTheFallenChoiceHandler(),
    RampagingGrowthChoiceHandler(),
)

__all__ = [
    "FeastOnTheFallenChoiceHandler",
    "P2_B6_45_CHOICE_HANDLERS",
    "RampagingGrowthChoiceHandler",
]
