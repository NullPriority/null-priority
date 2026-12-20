"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-341``
(``p2-b7-41``).

1. ``BrightflameChoiceHandler`` — Auto-continues Brightflame's resolution for
   its targeted creature and chosen X, dealing X damage to the target creature
   and each other creature sharing a color with it, and gaining that much life.
2. ``CerebralVortexChoiceHandler`` — Auto-continues Cerebral Vortex's
   resolution for its targeted player, making them draw two cards and then
   dealing damage equal to the number of cards they've drawn this turn.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_41_runtime import (
    BRIGHTFLAME_CAPABILITY,
    BRIGHTFLAME_HANDLER_ID,
    BRIGHTFLAME_OP,
    CEREBRAL_VORTEX_CAPABILITY,
    CEREBRAL_VORTEX_HANDLER_ID,
    CEREBRAL_VORTEX_OP,
    BrightflameIntent,
    CerebralVortexIntent,
    _resolve_target_player,
    _resolve_target_ref,
    _resolve_x_value,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
)


class BrightflameChoiceHandler:
    handler_id: str = BRIGHTFLAME_HANDLER_ID
    operation: str = BRIGHTFLAME_OP
    capability: str = BRIGHTFLAME_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 107.3a",
        "CR 119.3",
        "CR 120.1",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (BRIGHTFLAME_CAPABILITY,)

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
        x_value = _resolve_x_value(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["x_value"] = x_value

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_brightflame_radiance"),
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
        x_value = _resolve_x_value(effect, item)

        intent = BrightflameIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            x_value=x_value,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class CerebralVortexChoiceHandler:
    handler_id: str = CEREBRAL_VORTEX_HANDLER_ID
    operation: str = CEREBRAL_VORTEX_OP
    capability: str = CEREBRAL_VORTEX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.1", "CR 121.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (CEREBRAL_VORTEX_CAPABILITY,)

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
        target_player = _resolve_target_player(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_player"] = target_player

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_cerebral_vortex"),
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
        target_player = str(
            effect.get("target_player") or _resolve_target_player(effect, item)
        )

        intent = CerebralVortexIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_player=target_player,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_41_CHOICE_HANDLERS: tuple[Any, ...] = (
    BrightflameChoiceHandler(),
    CerebralVortexChoiceHandler(),
)
