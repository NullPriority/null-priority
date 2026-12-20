"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-249``
(``p2-b6-09``).

1. ``GiantOpportunityChoiceHandler`` — Offers the optional choice to sacrifice
   two Foods (when the controller controls at least 2 Food permanents) or
   create three Food tokens.
2. ``GiantOpportunitySacrificeChoiceHandler`` — Selects the two distinct Food
   permanents to sacrifice and creates a 7/7 green Giant creature token.
3. ``HeirOfTheAncientFangChoiceHandler`` — Replacement entry handler: adds a
   +1/+1 counter if the controller controls a modified creature (CR 700.9).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_09_runtime import (
    GIANT_OPPORTUNITY_CAPABILITY,
    GIANT_OPPORTUNITY_HANDLER_ID,
    GIANT_OPPORTUNITY_NAME,
    GIANT_OPPORTUNITY_OP,
    GIANT_OPPORTUNITY_SACRIFICE_HANDLER_ID,
    GIANT_OPPORTUNITY_SACRIFICE_OP,
    GIANT_OPTION_CREATE_FOODS,
    GIANT_OPTION_SACRIFICE_TWO,
    HEIR_OF_THE_ANCIENT_FANG_CAPABILITY,
    HEIR_OF_THE_ANCIENT_FANG_HANDLER_ID,
    HEIR_OF_THE_ANCIENT_FANG_OP,
    GiantOpportunityIntent,
    HeirOfTheAncientFangIntent,
    legal_food_refs,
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


def _extract_choice_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "mode"):
            if key in response:
                return _extract_choice_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, (list, tuple)) and all(isinstance(x, str) for x in response):
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "sacrifice_food_refs",
            "food_refs",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported multi-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class GiantOpportunityChoiceHandler:
    handler_id: str = GIANT_OPPORTUNITY_HANDLER_ID
    operation: str = GIANT_OPPORTUNITY_OP
    capability: str = GIANT_OPPORTUNITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 608.2d", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (GIANT_OPPORTUNITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        foods = legal_food_refs(host_or_query, controller)
        if len(foods) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GiantOpportunityIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_food_refs=(),
                    ),
                ),
                auto_continue=AutoContinue(reason="fewer_than_two_foods"),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIANT_OPPORTUNITY_NAME}: You may sacrifice two Foods to create a 7/7 green Giant token, or create three Food tokens.",
            choice=ScalarChoice(
                field_name="option",
                legal_values=(GIANT_OPTION_SACRIFICE_TWO, GIANT_OPTION_CREATE_FOODS),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIANT_OPPORTUNITY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "available_foods": len(foods),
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
        option = _extract_choice_value(response, "option")
        if option == GIANT_OPTION_CREATE_FOODS:
            return SemanticChoiceCompletion(
                intents=(
                    GiantOpportunityIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_food_refs=(),
                    ),
                )
            )
        if option != GIANT_OPTION_SACRIFICE_TWO:
            raise SemanticChoiceError(f"Illegal Giant Opportunity option: {option}")
        foods = legal_food_refs(host_or_query, controller)
        if len(foods) < 2:
            raise SemanticChoiceError("Cannot sacrifice two Foods with fewer than two legal Foods")
        next_effect = FrozenMap(
            {
                "op": GIANT_OPPORTUNITY_SACRIFICE_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class GiantOpportunitySacrificeChoiceHandler:
    handler_id: str = GIANT_OPPORTUNITY_SACRIFICE_HANDLER_ID
    operation: str = GIANT_OPPORTUNITY_SACRIFICE_OP
    capability: str = GIANT_OPPORTUNITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 608.2d", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (GIANT_OPPORTUNITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        foods = legal_food_refs(host_or_query, controller)
        if len(foods) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GiantOpportunityIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_food_refs=(),
                    ),
                ),
                auto_continue=AutoContinue(reason="fewer_than_two_foods"),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIANT_OPPORTUNITY_NAME}: Choose two Foods to sacrifice.",
            choice=ObjectChoice(
                field_name="sacrifice_food_refs",
                legal_refs=foods,
                zones=("battlefield",),
                minimum=2,
                maximum=min(2, len(foods)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIANT_OPPORTUNITY_NAME,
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
        chosen = _extract_refs(response, "sacrifice_food_refs")
        if len(chosen) != 2 or len(set(chosen)) != 2:
            raise SemanticChoiceError(
                f"Giant Opportunity requires exactly 2 distinct Food refs, got {chosen!r}"
            )
        legal = set(legal_food_refs(host_or_query, controller))
        for ref in chosen:
            if ref not in legal:
                raise SemanticChoiceError(f"Illegal Food ref for Giant Opportunity: {ref}")
        return SemanticChoiceCompletion(
            intents=(
                GiantOpportunityIntent(
                    controller=controller,
                    source_ref=source_ref,
                    sacrifice_food_refs=chosen,
                ),
            )
        )


@dataclass(frozen=True)
class HeirOfTheAncientFangChoiceHandler:
    handler_id: str = HEIR_OF_THE_ANCIENT_FANG_HANDLER_ID
    operation: str = HEIR_OF_THE_ANCIENT_FANG_OP
    capability: str = HEIR_OF_THE_ANCIENT_FANG_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1a", "CR 614.1c", "CR 700.9")
    capability_dependencies: tuple[str, ...] = (HEIR_OF_THE_ANCIENT_FANG_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or source_ref)
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                HeirOfTheAncientFangIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            auto_continue=AutoContinue(reason="replacement_enters_check"),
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
        target_ref = str(effect.get("target_ref") or source_ref)
        return SemanticChoiceCompletion(
            intents=(
                HeirOfTheAncientFangIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            )
        )


P2_B6_09_CHOICE_HANDLERS: tuple[Any, ...] = (
    GiantOpportunityChoiceHandler(),
    GiantOpportunitySacrificeChoiceHandler(),
    HeirOfTheAncientFangChoiceHandler(),
)
