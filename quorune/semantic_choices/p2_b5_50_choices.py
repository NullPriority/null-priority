"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-230``
(``p2-b5-50``).

1. ``MokuMeanderingDrummerChoiceHandler`` — Optional ``{1}`` payment when you
   cast a noncreature spell; if paid, Moku gets +2/+1 and creatures you control
   gain haste until end of turn.
2. ``RecklessBlazeChoiceHandler`` — Resolves Reckless Blaze (no target choice
   required) via ``RecklessBlazeIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_50_runtime import (
    MOKU_CAPABILITY,
    MOKU_HANDLER_ID,
    MOKU_NAME,
    MOKU_OP,
    MOKU_OPTION_DECLINE,
    MOKU_OPTION_PAY,
    RECKLESS_BLAZE_CAPABILITY,
    RECKLESS_BLAZE_HANDLER_ID,
    RECKLESS_BLAZE_NAME,
    RECKLESS_BLAZE_OP,
    MokuMeanderingDrummerIntent,
    RecklessBlazeIntent,
    can_pay_moku_generic_1,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "decision", "option"):
            if key in response:
                return _extract_scalar_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported scalar response: {type(response).__name__}")


@dataclass(frozen=True)
class MokuMeanderingDrummerChoiceHandler:
    handler_id: str = MOKU_HANDLER_ID
    operation: str = MOKU_OP
    capability: str = MOKU_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 603.12",
        "CR 613.4c",
        "CR 613.6",
        "CR 702.10",
    )
    capability_dependencies: tuple[str, ...] = (MOKU_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        if not can_pay_moku_generic_1(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_mana_for_optional_cost"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{MOKU_NAME}: You may pay {{1}}.",
            choice=ScalarChoice(
                field_name="pay_generic_1",
                legal_values=(MOKU_OPTION_PAY, MOKU_OPTION_DECLINE),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MOKU_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        decision = _extract_scalar_value(response, "pay_generic_1")
        if decision not in (MOKU_OPTION_PAY, MOKU_OPTION_DECLINE):
            raise SemanticChoiceError(f"Illegal Moku payment decision: {decision}")
        paid = decision == MOKU_OPTION_PAY
        if paid and not can_pay_moku_generic_1(host_or_query, controller):
            raise SemanticChoiceError("Controller cannot pay {1} for Moku, Meandering Drummer")
        intent = MokuMeanderingDrummerIntent(
            controller=controller,
            source_ref=source_ref,
            paid=paid,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class RecklessBlazeChoiceHandler:
    handler_id: str = RECKLESS_BLAZE_HANDLER_ID
    operation: str = RECKLESS_BLAZE_OP
    capability: str = RECKLESS_BLAZE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 603.7",
        "CR 608.2",
        "CR 700.4",
        "CR 704.5g",
    )
    capability_dependencies: tuple[str, ...] = (RECKLESS_BLAZE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="no_choice_required"),
            continuation_effect=None,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        intent = RecklessBlazeIntent(
            controller=controller,
            source_ref=source_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B5_50_CHOICE_HANDLERS: tuple[Any, ...] = (
    MokuMeanderingDrummerChoiceHandler(),
    RecklessBlazeChoiceHandler(),
)
