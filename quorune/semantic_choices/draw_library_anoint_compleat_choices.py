"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-281``
(``p2-b6-41``).

1. ``AnointWithAfflictionChoiceHandler`` — Targets any battlefield creature
   (even MV > 3 or controller poison < 3). On resolution, exiles it if its
   mana value is 3 or less or its controller has three or more poison counters.
2. ``CompleatDevotionChoiceHandler`` — Targets a battlefield creature you
   control. On resolution, gives it +2/+2 until end of turn, and if that
   creature has toxic, draws a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.draw_library_anoint_compleat_runtime import (
    ANOINT_CAPABILITY,
    ANOINT_HANDLER_ID,
    ANOINT_NAME,
    ANOINT_OP,
    COMPLEAT_CAPABILITY,
    COMPLEAT_HANDLER_ID,
    COMPLEAT_NAME,
    COMPLEAT_OP,
    AnointWithAfflictionIntent,
    CompleatDevotionIntent,
    legal_battlefield_creatures,
    legal_controlled_battlefield_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class AnointWithAfflictionChoiceHandler:
    handler_id: str = ANOINT_HANDLER_ID
    operation: str = ANOINT_OP
    capability: str = ANOINT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 202.3", "CR 406.1", "CR 608.2", "CR 702.160")
    capability_dependencies: tuple[str, ...] = (ANOINT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ANOINT_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ANOINT_NAME,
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
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target creature for {ANOINT_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                AnointWithAfflictionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class CompleatDevotionChoiceHandler:
    handler_id: str = COMPLEAT_HANDLER_ID
    operation: str = COMPLEAT_OP
    capability: str = COMPLEAT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 121.1", "CR 608.2", "CR 613.4c", "CR 702.164")
    capability_dependencies: tuple[str, ...] = (COMPLEAT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_controlled_battlefield_creatures(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{COMPLEAT_NAME}: Choose target creature you control.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMPLEAT_NAME,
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
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal controlled creature target for {COMPLEAT_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                CompleatDevotionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    power_bonus=2,
                    toughness_bonus=2,
                ),
            ),
        )


P2_B6_41_CHOICE_HANDLERS = (
    AnointWithAfflictionChoiceHandler(),
    CompleatDevotionChoiceHandler(),
)
