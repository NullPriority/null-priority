"""Semantic choice handlers for First Response (auto-continue upkeep
intervening-if trigger) and Sanctified Charge (auto-continue instant anthem and
white-creature first strike grant).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.upkeep_life_loss_token_and_color_anthem import (
    FIRST_RESPONSE_CAPABILITY,
    FIRST_RESPONSE_HANDLER_ID,
    FIRST_RESPONSE_NAME,
    FIRST_RESPONSE_OP,
    FirstResponseUpkeepTokenIntent,
    SANCTIFIED_CHARGE_CAPABILITY,
    SANCTIFIED_CHARGE_HANDLER_ID,
    SANCTIFIED_CHARGE_NAME,
    SANCTIFIED_CHARGE_OP,
    SanctifiedChargeIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


def _extract_turn_sequence(effect: Mapping[str, Any]) -> int | None:
    raw = effect.get("turn_sequence")
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


@dataclass(frozen=True)
class FirstResponseChoiceHandler:
    handler_id: str = FIRST_RESPONSE_HANDLER_ID
    operation: str = FIRST_RESPONSE_OP
    capability: str = FIRST_RESPONSE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 111.2",
        "CR 119.3",
        "CR 120.3",
        "CR 302.6",
        "CR 503.1",
        "CR 603.2",
        "CR 603.4",
    )
    capability_dependencies: tuple[str, ...] = (FIRST_RESPONSE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{FIRST_RESPONSE_NAME}: missing controller")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _extract_turn_sequence(effect)
        raw_flag = effect.get("lost_life_last_turn")
        lost_flag = bool(raw_flag) if isinstance(raw_flag, bool) else None
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="first_response_upkeep_trigger"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                FirstResponseUpkeepTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                    lost_life_last_turn=lost_flag,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(),
            repeat_effect=False,
        )


@dataclass(frozen=True)
class SanctifiedChargeChoiceHandler:
    handler_id: str = SANCTIFIED_CHARGE_HANDLER_ID
    operation: str = SANCTIFIED_CHARGE_OP
    capability: str = SANCTIFIED_CHARGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 514.2",
        "CR 608.2c",
        "CR 611.2c",
        "CR 613.1f",
        "CR 613.4c",
        "CR 702.7a",
        "CR 702.7b",
    )
    capability_dependencies: tuple[str, ...] = (SANCTIFIED_CHARGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{SANCTIFIED_CHARGE_NAME}: missing controller")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _extract_turn_sequence(effect)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="sanctified_charge_no_choice"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                SanctifiedChargeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(),
            repeat_effect=False,
        )


UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_CHOICE_HANDLERS: tuple[Any, ...] = (
    FirstResponseChoiceHandler(),
    SanctifiedChargeChoiceHandler(),
)
