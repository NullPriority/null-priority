"""Semantic choice handlers for loyalty mill-drain, subtype shrink, and turn-duration
subtype graveyard casting permissions.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.loyalty_zombie_graveyard import (
    DEFAULT_DRAIN_LIFE_GAIN,
    DEFAULT_DRAIN_LIFE_LOSS,
    DEFAULT_MILL_COUNT,
    DEFAULT_SUBTYPE,
    LOYALTY_SUBTYPE_SHRINK_HANDLER_ID,
    LOYALTY_SUBTYPE_SHRINK_OP,
    MILL_ZOMBIE_DRAIN_CAPABILITY,
    MILL_ZOMBIE_DRAIN_HANDLER_ID,
    MILL_ZOMBIE_DRAIN_OP,
    TURN_SUBTYPE_GY_CAST_CAPABILITY,
    TURN_SUBTYPE_GY_CAST_HANDLER_ID,
    TURN_SUBTYPE_GY_CAST_OP,
    GrantTurnSubtypeGraveyardCastIntent,
    LoyaltySubtypeShrinkIntent,
    MillConditionalSubtypeDrainIntent,
    legal_battlefield_creature_refs,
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
    shared_extract_str_01e289f5 as _extract_str,
)


def _extract_announced_target_ref(item: Any, effect: Mapping[str, Any]) -> str:
    for key in ("target_ref", "card", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip() and not raw.startswith("$"):
            return raw.strip()
    targets = getattr(item, "targets", None) or getattr(item, "chosen_targets", None)
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "object_id", "card_ref"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    return ""


@dataclass(frozen=True)
class MillConditionalSubtypeDrainChoiceHandler:
    """Prepare the untargeted mill-N conditional subtype drain loyalty effect."""

    handler_id: str = MILL_ZOMBIE_DRAIN_HANDLER_ID
    operation: str = MILL_ZOMBIE_DRAIN_OP
    capability: str = MILL_ZOMBIE_DRAIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 606.4",
        "CR 606.6",
        "CR 614.1a",
        "CR 701.17a",
        "CR 701.17c",
        "CR 704.5b",
    )
    capability_dependencies: tuple[str, ...] = (MILL_ZOMBIE_DRAIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        del host_or_query
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        mill_count = int(effect.get("mill_count", DEFAULT_MILL_COUNT))
        subtype = str(effect.get("subtype", DEFAULT_SUBTYPE) or DEFAULT_SUBTYPE).strip().lower()
        life_loss = int(effect.get("life_loss", DEFAULT_DRAIN_LIFE_LOSS))
        life_gain = int(effect.get("life_gain", DEFAULT_DRAIN_LIFE_GAIN))
        loyalty_delta = int(effect.get("loyalty_delta", 1))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="loyalty_mill_conditional_subtype_drain"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                MillConditionalSubtypeDrainIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mill_count=mill_count,
                    subtype=subtype,
                    life_loss=life_loss,
                    life_gain=life_gain,
                    loyalty_delta=loyalty_delta,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        del host_or_query, item, effect, request, response
        raise SemanticChoiceError("Mill conditional subtype drain takes no follow-up choice.")


@dataclass(frozen=True)
class LoyaltySubtypeShrinkChoiceHandler:
    """Prepare/complete target creature selection for loyalty -X/-X by subtype count."""

    handler_id: str = LOYALTY_SUBTYPE_SHRINK_HANDLER_ID
    operation: str = LOYALTY_SUBTYPE_SHRINK_OP
    capability: str = "continuous.resolution.fixed_characteristics_until_end_of_turn"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 606.4",
        "CR 608.2b",
        "CR 608.2h",
        "CR 611.2a",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
    )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        subtype = str(effect.get("subtype", DEFAULT_SUBTYPE) or DEFAULT_SUBTYPE).strip().lower()
        loyalty_delta = int(effect.get("loyalty_delta", -2))
        legal_refs = legal_battlefield_creature_refs(host_or_query)
        announced_ref = _extract_announced_target_ref(item, effect)

        if announced_ref:
            fizzled = announced_ref not in legal_refs
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="loyalty_subtype_shrink_illegal_target"
                    if fizzled
                    else "loyalty_subtype_shrink_announced_target"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    LoyaltySubtypeShrinkIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=announced_ref,
                        subtype=subtype,
                        loyalty_delta=loyalty_delta,
                        fizzled=fizzled,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="loyalty_subtype_shrink_no_legal_creatures"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    LoyaltySubtypeShrinkIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        subtype=subtype,
                        loyalty_delta=loyalty_delta,
                        fizzled=True,
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature to get -X/-X until end of turn (X = {subtype}s you control).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "subtype": subtype,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "subtype": subtype,
                    "loyalty_delta": loyalty_delta,
                    "legal_refs": legal_refs,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        del request
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        subtype = str(effect.get("subtype", DEFAULT_SUBTYPE) or DEFAULT_SUBTYPE).strip().lower()
        loyalty_delta = int(effect.get("loyalty_delta", -2))
        legal_refs = set(effect.get("legal_refs") or legal_battlefield_creature_refs(host_or_query))
        chosen_ref = _extract_str(response, "target_ref", "card_ref", "ref", "value", "choice")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target creature for loyalty subtype shrink: {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                LoyaltySubtypeShrinkIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen_ref,
                    subtype=subtype,
                    loyalty_delta=loyalty_delta,
                    fizzled=False,
                ),
            )
        )


@dataclass(frozen=True)
class GrantTurnSubtypeGraveyardCastChoiceHandler:
    """Prepare the untargeted turn-duration subtype graveyard cast permission effect."""

    handler_id: str = TURN_SUBTYPE_GY_CAST_HANDLER_ID
    operation: str = TURN_SUBTYPE_GY_CAST_OP
    capability: str = TURN_SUBTYPE_GY_CAST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 404.1",
        "CR 601.2",
        "CR 601.3",
        "CR 606.4",
        "CR 611.2a",
    )
    capability_dependencies: tuple[str, ...] = (TURN_SUBTYPE_GY_CAST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        del host_or_query
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        subtype = str(effect.get("subtype", DEFAULT_SUBTYPE) or DEFAULT_SUBTYPE).strip().lower()
        loyalty_delta = int(effect.get("loyalty_delta", -3))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="loyalty_grant_turn_subtype_graveyard_cast"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                GrantTurnSubtypeGraveyardCastIntent(
                    controller=controller,
                    source_ref=source_ref,
                    subtype=subtype,
                    loyalty_delta=loyalty_delta,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        del host_or_query, item, effect, request, response
        raise SemanticChoiceError(
            "Turn-duration subtype graveyard cast grant takes no follow-up choice."
        )


LOYALTY_SUBTYPE_GRAVEYARD_CHOICE_HANDLERS = (
    MillConditionalSubtypeDrainChoiceHandler(),
    LoyaltySubtypeShrinkChoiceHandler(),
    GrantTurnSubtypeGraveyardCastChoiceHandler(),
)


__all__ = [
    "GrantTurnSubtypeGraveyardCastChoiceHandler",
    "LOYALTY_SUBTYPE_GRAVEYARD_CHOICE_HANDLERS",
    "LoyaltySubtypeShrinkChoiceHandler",
    "MillConditionalSubtypeDrainChoiceHandler",
]
