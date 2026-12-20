"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-299``
(``p2-b6-59``).

1. ``KamisFlareChoiceHandler`` — Selects a target creature or planeswalker on
   the battlefield for Kami's Flare, deals 3 damage to it, and deals 2 damage to
   that permanent's controller if the spell's controller controls a modified
   creature (CR 700.9) on resolution.
2. ``OldRutsteinChoiceHandler`` — Auto-continues Old Rutstein's ETB/upkeep
   triggered ability to mill a card and create the corresponding Treasure,
   1/1 green Insect, and/or Blood token(s).
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_59_runtime import (
    KAMIS_FLARE_CAPABILITY,
    KAMIS_FLARE_HANDLER_ID,
    KAMIS_FLARE_NAME,
    KAMIS_FLARE_OP,
    OLD_RUTSTEIN_CAPABILITY,
    OLD_RUTSTEIN_HANDLER_ID,
    OLD_RUTSTEIN_NAME,
    OLD_RUTSTEIN_OP,
    KamisFlareResolveIntent,
    OldRutsteinMillIntent,
    _legal_kamis_flare_target_refs,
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
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


class KamisFlareChoiceHandler:
    handler_id: str = KAMIS_FLARE_HANDLER_ID
    operation: str = KAMIS_FLARE_OP
    capability: str = KAMIS_FLARE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 120.3", "CR 608.2", "CR 700.9")
    capability_dependencies: tuple[str, ...] = (KAMIS_FLARE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_kamis_flare_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{KAMIS_FLARE_NAME}: choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": KAMIS_FLARE_NAME,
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
        legal_refs = request.choice.legal_refs
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {KAMIS_FLARE_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                KamisFlareResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
        )


class OldRutsteinChoiceHandler:
    handler_id: str = OLD_RUTSTEIN_HANDLER_ID
    operation: str = OLD_RUTSTEIN_OP
    capability: str = OLD_RUTSTEIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10", "CR 503.1", "CR 603.1", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (OLD_RUTSTEIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="no_choice_required"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                OldRutsteinMillIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                OldRutsteinMillIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
        )


P2_B6_59_CHOICE_HANDLERS = (
    KamisFlareChoiceHandler(),
    OldRutsteinChoiceHandler(),
)
