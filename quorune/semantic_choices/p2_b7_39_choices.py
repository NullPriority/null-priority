"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-339``
(``p2-b7-39``).

1. ``VigorMortisChoiceHandler`` — Reanimates target creature card from
   controller's graveyard to the battlefield; if ``{G}`` was spent to cast the
   spell, that creature enters with an additional ``+1/+1`` counter on it.
2. ``AgrusKosAttackPumpChoiceHandler`` — Auto-continues Agrus Kos, Wojek
   Veteran's attack trigger, giving attacking red creatures ``+2/+0`` and
   attacking white creatures ``+0/+2`` until end of turn.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_39_runtime import (
    AGRUS_KOS_CAPABILITY,
    AGRUS_KOS_HANDLER_ID,
    AGRUS_KOS_NAME,
    AGRUS_KOS_OP,
    VIGOR_MORTIS_CAPABILITY,
    VIGOR_MORTIS_HANDLER_ID,
    VIGOR_MORTIS_NAME,
    VIGOR_MORTIS_OP,
    AgrusKosAttackPumpIntent,
    VigorMortisIntent,
    _resolve_target_ref,
    _was_green_spent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
)


class VigorMortisChoiceHandler:
    handler_id: str = VIGOR_MORTIS_HANDLER_ID
    operation: str = VIGOR_MORTIS_OP
    capability: str = VIGOR_MORTIS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.4e",
        "CR 122.1a",
        "CR 608.2",
        "CR 608.2b",
        "CR 614.1c",
    )
    capability_dependencies: tuple[str, ...] = (VIGOR_MORTIS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _resolve_target_ref(effect, item)
        green_spent = _was_green_spent(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["green_spent"] = green_spent

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_vigor_mortis"),
            continuation_effect=FrozenMap(cont),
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
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        green_spent = _was_green_spent(effect, item)
        intent = VigorMortisIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            green_spent=green_spent,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class AgrusKosAttackPumpChoiceHandler:
    handler_id: str = AGRUS_KOS_HANDLER_ID
    operation: str = AGRUS_KOS_OP
    capability: str = AGRUS_KOS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 508.1",
        "CR 603.2",
        "CR 608.2",
        "CR 611.2",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (AGRUS_KOS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_agrus_kos_attack_pump"),
            continuation_effect=FrozenMap(cont),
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
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        intent = AgrusKosAttackPumpIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_39_CHOICE_HANDLERS: tuple[Any, ...] = (
    VigorMortisChoiceHandler(),
    AgrusKosAttackPumpChoiceHandler(),
)
