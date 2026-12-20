"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-331``
(``p2-b7-31``).

1. ``PackMastiffChoiceHandler`` — Each creature you control named Pack Mastiff
   gets +1/+0 until end of turn (auto-continue).
2. ``WakerootElementalChoiceHandler`` — Untap target land you control; it
   becomes a 5/5 Elemental creature with haste (still a land) for as long as
   it remains on the battlefield. Auto-continues when ``target_ref`` is already
   bound; otherwise prompts for a controlled land via ``ObjectChoice``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_31_runtime import (
    PACK_MASTIFF_CAPABILITY,
    PACK_MASTIFF_HANDLER_ID,
    PACK_MASTIFF_NAME,
    PACK_MASTIFF_OP,
    WAKEROOT_ELEMENTAL_CAPABILITY,
    WAKEROOT_ELEMENTAL_HANDLER_ID,
    WAKEROOT_ELEMENTAL_NAME,
    WAKEROOT_ELEMENTAL_OP,
    PackMastiffPumpIntent,
    WakerootElementalAnimateIntent,
    _card_by_ref,
    is_land_controlled_by,
    legal_controlled_land_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_target_ref_response(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("target_ref", "ref", "value", "choice"):
            if key in response:
                return _extract_target_ref_response(response[key])
    if isinstance(response, (list, tuple)) and len(response) == 1:
        return _extract_target_ref_response(response[0])
    raise SemanticChoiceError(
        f"Expected target land ref for '{WAKEROOT_ELEMENTAL_NAME}', got {response!r}"
    )


@dataclass(frozen=True)
class PackMastiffChoiceHandler:
    handler_id: str = PACK_MASTIFF_HANDLER_ID
    operation: str = PACK_MASTIFF_OP
    capability: str = PACK_MASTIFF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 201.2",
        "CR 602.1",
        "CR 602.2",
        "CR 608.2g",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (PACK_MASTIFF_CAPABILITY,)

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
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="pack_mastiff_pump_named_pack_mastiff"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                PackMastiffPumpIntent(
                    controller=controller,
                    source_ref=source_ref,
                    power_delta=1,
                    toughness_delta=0,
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
        raise SemanticChoiceError(
            f"{PACK_MASTIFF_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class WakerootElementalChoiceHandler:
    handler_id: str = WAKEROOT_ELEMENTAL_HANDLER_ID
    operation: str = WAKEROOT_ELEMENTAL_OP
    capability: str = WAKEROOT_ELEMENTAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 205.1b",
        "CR 305.7",
        "CR 400.7",
        "CR 602.1",
        "CR 602.2",
        "CR 613.4b",
        "CR 702.10",
    )
    capability_dependencies: tuple[str, ...] = (WAKEROOT_ELEMENTAL_CAPABILITY,)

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
        target_ref = str(effect.get("target_ref") or "")

        if target_ref:
            target_card = _card_by_ref(host_or_query, target_ref)
            legal = is_land_controlled_by(host_or_query, target_card, controller)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "wakeroot_elemental_animate_land"
                        if legal
                        else "wakeroot_elemental_illegal_or_missing_target"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    WakerootElementalAnimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
            )

        legal_refs = legal_controlled_land_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="wakeroot_elemental_no_legal_lands"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    WakerootElementalAnimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{WAKEROOT_ELEMENTAL_NAME}: Choose target land you control to untap "
                f"and animate into a 5/5 Elemental creature with haste (still a land)."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WAKEROOT_ELEMENTAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_target_ref_response(response)
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target land for {WAKEROOT_ELEMENTAL_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                WakerootElementalAnimateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
        )


P2_B7_31_CHOICE_HANDLERS = (
    PackMastiffChoiceHandler(),
    WakerootElementalChoiceHandler(),
)
