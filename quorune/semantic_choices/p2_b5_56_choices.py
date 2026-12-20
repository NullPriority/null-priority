"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-236``
(``p2-b5-56``).

1. ``RuinousWaterbendingAdditionalCostChoiceHandler`` — Optional waterbend {4}
   additional cost when casting Ruinous Waterbending.
2. ``RuinousWaterbendingChoiceHandler`` — All creatures get -2/-2 until end of
   turn; if the additional cost was paid, registers the dies-gain-1-life rider.
3. ``TuiAndLaTappedChoiceHandler`` — Mandatory draw-a-card trigger when Tui and
   La become tapped.
4. ``TuiAndLaUntappedChoiceHandler`` — Mandatory +1/+1 counter trigger when Tui
   and La become untapped.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_mana_casting_07_runtime import (
    RUINOUS_WATERBENDING_ADDITIONAL_COST_CAPABILITY,
    RUINOUS_WATERBENDING_ADDITIONAL_COST_HANDLER_ID,
    RUINOUS_WATERBENDING_ADDITIONAL_COST_OP,
    RUINOUS_WATERBENDING_CAPABILITY,
    RUINOUS_WATERBENDING_HANDLER_ID,
    RUINOUS_WATERBENDING_LIFE_GAIN,
    RUINOUS_WATERBENDING_NAME,
    RUINOUS_WATERBENDING_OP,
    RUINOUS_WATERBENDING_OPTION_DECLINE,
    RUINOUS_WATERBENDING_OPTION_PAY,
    RUINOUS_WATERBENDING_POWER_DELTA,
    RUINOUS_WATERBENDING_TOUGHNESS_DELTA,
    RUINOUS_WATERBENDING_WATERBEND_GENERIC,
    TUI_AND_LA_COUNTER_COUNT,
    TUI_AND_LA_DRAW_COUNT,
    TUI_AND_LA_NAME,
    TUI_AND_LA_TAPPED_CAPABILITY,
    TUI_AND_LA_TAPPED_HANDLER_ID,
    TUI_AND_LA_TAPPED_OP,
    TUI_AND_LA_UNTAPPED_CAPABILITY,
    TUI_AND_LA_UNTAPPED_HANDLER_ID,
    TUI_AND_LA_UNTAPPED_OP,
    RuinousWaterbendingAdditionalCostIntent,
    RuinousWaterbendingIntent,
    TuiAndLaTappedIntent,
    TuiAndLaUntappedIntent,
    _current_turn_sequence,
    legal_waterbend_tap_candidates,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_mode_and_payment(
    response: Any,
    candidates: tuple[str, ...],
    generic_cost: int,
) -> tuple[tuple[str, ...], int]:
    """Parse waterbend choice response into ``(tap_refs, mana_paid)``."""
    if isinstance(response, str):
        token = response.strip().lower()
        if token == RUINOUS_WATERBENDING_OPTION_DECLINE:
            return (), 0
        if token == RUINOUS_WATERBENDING_OPTION_PAY:
            chosen = candidates[:generic_cost]
            return chosen, max(0, generic_cost - len(chosen))
        raise SemanticChoiceError(f"Unsupported waterbend response: {response!r}")

    if isinstance(response, Mapping):
        if response.get("pay") is False:
            return (), 0
        raw_mode = response.get("mode") or response.get("value") or response.get("choice")
        if isinstance(raw_mode, str) and raw_mode.strip().lower() == RUINOUS_WATERBENDING_OPTION_DECLINE:
            return (), 0
        raw_taps = response.get("tap_refs")
        if raw_taps is not None:
            if not isinstance(raw_taps, (list, tuple)):
                raise SemanticChoiceError("tap_refs must be a list or tuple of refs")
            tap_refs = tuple(str(r) for r in raw_taps)
        elif raw_mode is not None and str(raw_mode).strip().lower() == RUINOUS_WATERBENDING_OPTION_PAY:
            tap_refs = candidates[:generic_cost]
        else:
            tap_refs = ()
        raw_mana = response.get("mana_paid")
        if raw_mana is not None:
            mana_paid = int(raw_mana)
        else:
            mana_paid = max(0, generic_cost - len(tap_refs))
        return tap_refs, mana_paid

    raise SemanticChoiceError(f"Unsupported waterbend response type: {type(response).__name__}")


@dataclass(frozen=True)
class RuinousWaterbendingAdditionalCostChoiceHandler:
    handler_id: str = RUINOUS_WATERBENDING_ADDITIONAL_COST_HANDLER_ID
    operation: str = RUINOUS_WATERBENDING_ADDITIONAL_COST_OP
    capability: str = RUINOUS_WATERBENDING_ADDITIONAL_COST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 701.67")
    capability_dependencies: tuple[str, ...] = (RUINOUS_WATERBENDING_ADDITIONAL_COST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        generic_cost = int(effect.get("generic_cost", RUINOUS_WATERBENDING_WATERBEND_GENERIC))
        candidates = legal_waterbend_tap_candidates(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=(
                f"{RUINOUS_WATERBENDING_NAME}: You may waterbend {{{generic_cost}}} "
                "as an additional cost."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=(
                    RUINOUS_WATERBENDING_OPTION_DECLINE,
                    RUINOUS_WATERBENDING_OPTION_PAY,
                ),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RUINOUS_WATERBENDING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "generic_cost": generic_cost,
                    "tap_candidates": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=dict(effect),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        generic_cost = int(effect.get("generic_cost", RUINOUS_WATERBENDING_WATERBEND_GENERIC))
        turn_sequence = int(
            effect.get("turn_sequence")
            if isinstance(effect.get("turn_sequence"), int)
            else _current_turn_sequence(host_or_query)
        )
        candidates = legal_waterbend_tap_candidates(host_or_query, controller)
        tap_refs, mana_paid = _extract_mode_and_payment(response, candidates, generic_cost)
        intent = RuinousWaterbendingAdditionalCostIntent(
            actor=controller,
            source_ref=source_ref,
            tap_refs=tap_refs,
            mana_paid=mana_paid,
            generic_cost=generic_cost,
            turn_sequence=turn_sequence,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class RuinousWaterbendingChoiceHandler:
    handler_id: str = RUINOUS_WATERBENDING_HANDLER_ID
    operation: str = RUINOUS_WATERBENDING_OP
    capability: str = RUINOUS_WATERBENDING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 603.7", "CR 608.2", "CR 613.4c", "CR 700.4")
    capability_dependencies: tuple[str, ...] = (RUINOUS_WATERBENDING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="no_choice_required"),
            continuation_effect=dict(effect),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        power_delta = int(effect.get("power_delta", RUINOUS_WATERBENDING_POWER_DELTA))
        toughness_delta = int(effect.get("toughness_delta", RUINOUS_WATERBENDING_TOUGHNESS_DELTA))
        life_gain = int(effect.get("life_gain", RUINOUS_WATERBENDING_LIFE_GAIN))
        paid = bool(effect.get("additional_cost_paid", False))
        turn_sequence = int(
            effect.get("turn_sequence")
            if isinstance(effect.get("turn_sequence"), int)
            else _current_turn_sequence(host_or_query)
        )
        intent = RuinousWaterbendingIntent(
            actor=controller,
            source_ref=source_ref,
            power_delta=power_delta,
            toughness_delta=toughness_delta,
            life_gain=life_gain,
            additional_cost_paid=paid,
            turn_sequence=turn_sequence,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class TuiAndLaTappedChoiceHandler:
    handler_id: str = TUI_AND_LA_TAPPED_HANDLER_ID
    operation: str = TUI_AND_LA_TAPPED_OP
    capability: str = TUI_AND_LA_TAPPED_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 603.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (TUI_AND_LA_TAPPED_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mandatory_trigger"),
            continuation_effect=dict(effect),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        draw_count = int(effect.get("draw_count", TUI_AND_LA_DRAW_COUNT))
        turn_sequence = int(
            effect.get("turn_sequence")
            if isinstance(effect.get("turn_sequence"), int)
            else _current_turn_sequence(host_or_query)
        )
        intent = TuiAndLaTappedIntent(
            actor=controller,
            source_ref=source_ref,
            draw_count=draw_count,
            turn_sequence=turn_sequence,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class TuiAndLaUntappedChoiceHandler:
    handler_id: str = TUI_AND_LA_UNTAPPED_HANDLER_ID
    operation: str = TUI_AND_LA_UNTAPPED_OP
    capability: str = TUI_AND_LA_UNTAPPED_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 603.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (TUI_AND_LA_UNTAPPED_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mandatory_trigger"),
            continuation_effect=dict(effect),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        counter_count = int(effect.get("counter_count", TUI_AND_LA_COUNTER_COUNT))
        turn_sequence = int(
            effect.get("turn_sequence")
            if isinstance(effect.get("turn_sequence"), int)
            else _current_turn_sequence(host_or_query)
        )
        intent = TuiAndLaUntappedIntent(
            actor=controller,
            source_ref=source_ref,
            counter_count=counter_count,
            turn_sequence=turn_sequence,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_56_CHOICE_HANDLERS: tuple[Any, ...] = (
    RuinousWaterbendingAdditionalCostChoiceHandler(),
    RuinousWaterbendingChoiceHandler(),
    TuiAndLaTappedChoiceHandler(),
    TuiAndLaUntappedChoiceHandler(),
)
