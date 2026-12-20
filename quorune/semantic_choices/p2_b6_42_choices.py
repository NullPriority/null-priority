"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-282``
(``p2-b6-42``).

Hexgold Slash:
1. ``HexgoldSlashChoiceHandler`` — Selects a target creature on the battlefield
   and deals 2 damage to it (4 damage instead if that creature has toxic).

Chandra's Pyreling:
2. ``ChandrasPyrelingChoiceHandler`` — Auto-continuing trigger handler that
   gives Chandra's Pyreling +1/+0 and double strike until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_42_runtime import (
    CHANDRAS_PYRELING_CAPABILITY,
    CHANDRAS_PYRELING_HANDLER_ID,
    CHANDRAS_PYRELING_NAME,
    CHANDRAS_PYRELING_OP,
    ChandrasPyrelingIntent,
    HEXGOLD_SLASH_CAPABILITY,
    HEXGOLD_SLASH_HANDLER_ID,
    HEXGOLD_SLASH_NAME,
    HEXGOLD_SLASH_OP,
    HexgoldSlashIntent,
    legal_battlefield_creatures,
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
    if response is None:
        return ""
    if isinstance(response, str):
        return "" if response.lower() in ("", "decline", "none") else response
    if isinstance(response, (list, tuple)):
        if len(response) != 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected single string ref for '{field_name}', got {response!r}"
            )
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported object choice response for '{field_name}': {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# Hexgold Slash handler
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HexgoldSlashChoiceHandler:
    handler_id: str = HEXGOLD_SLASH_HANDLER_ID
    operation: str = HEXGOLD_SLASH_OP
    capability: str = HEXGOLD_SLASH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 608.2", "CR 702.164")
    capability_dependencies: tuple[str, ...] = (HEXGOLD_SLASH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("player") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    value=FrozenMap({"target": target_ref}),
                    reason="target_prebound",
                ),
                continuation_effect=FrozenMap({}),
            )

        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    value=FrozenMap({"target": ""}),
                    reason="no_legal_creatures",
                ),
                continuation_effect=FrozenMap({}),
            )

        choice = ObjectChoice(
            field_name="target",
            zones=("battlefield",),
            candidates=legal_refs,
            minimum=1,
            maximum=min(1, len(legal_refs)),
        )
        request = SemanticChoiceRequest(
            prompt=f"{HEXGOLD_SLASH_NAME}: Choose target creature to deal 2 damage to (4 if it has toxic).",
            choice=choice,
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "legal_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("player") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", "") or "")

        target_ref = _extract_single_ref(response, "target")
        if target_ref and not effect.get("target_ref"):
            legal_refs = legal_battlefield_creatures(host_or_query)
            if legal_refs and target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{HEXGOLD_SLASH_NAME}: illegal creature target {target_ref!r}"
                )

        intent = HexgoldSlashIntent(
            controller=controller,
            source_object_id=source_object_id,
            source_ref=source_ref,
            target_ref=target_ref,
            stack_ref=stack_ref,
        )
        return SemanticChoiceCompletion(
            normalized_response=FrozenMap({"target": target_ref}),
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# Chandra's Pyreling handler
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ChandrasPyrelingChoiceHandler:
    handler_id: str = CHANDRAS_PYRELING_HANDLER_ID
    operation: str = CHANDRAS_PYRELING_OP
    capability: str = CHANDRAS_PYRELING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 613.4c", "CR 702.4")
    capability_dependencies: tuple[str, ...] = (CHANDRAS_PYRELING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                value=FrozenMap({"apply": True}),
                reason="triggered_effect_no_choice",
            ),
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("player") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", "") or "")
        raw_amount = effect.get("damage_amount", 0)
        damage_amount = int(raw_amount) if isinstance(raw_amount, int) and not isinstance(raw_amount, bool) else 0
        intent = ChandrasPyrelingIntent(
            controller=controller,
            source_object_id=source_object_id,
            source_ref=source_ref,
            stack_ref=stack_ref,
            damage_source_ref=str(effect.get("damage_source_ref") or ""),
            damaged_player=str(effect.get("damaged_player") or ""),
            damage_amount=damage_amount,
            is_combat=bool(effect.get("is_combat", False)),
        )
        return SemanticChoiceCompletion(
            normalized_response=FrozenMap({"apply": True}),
            intents=(intent,),
            prepend_effects=(),
        )


P2_B6_42_CHOICE_HANDLERS: tuple[Any, ...] = (
    HexgoldSlashChoiceHandler(),
    ChandrasPyrelingChoiceHandler(),
)

__all__ = [
    "ChandrasPyrelingChoiceHandler",
    "HexgoldSlashChoiceHandler",
    "P2_B6_42_CHOICE_HANDLERS",
]
