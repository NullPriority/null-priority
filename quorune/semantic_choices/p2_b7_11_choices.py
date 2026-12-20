"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-311``
(``p2-b7-11``).

1. ``FaridehsFireballChoiceHandler`` — Target creature or planeswalker for
   5 damage, then roll a d20 (1–9: 2 damage to each player; 10–20: 2 damage to
   each opponent).
2. ``FlunkChoiceHandler`` — Target creature gets -X/-X until end of turn,
   where X is max(0, 7 - cards in that creature's controller's hand).
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_11_runtime import (
    FARIDEHS_FIREBALL_CAPABILITY,
    FARIDEHS_FIREBALL_HANDLER_ID,
    FARIDEHS_FIREBALL_OP,
    FLUNK_CAPABILITY,
    FLUNK_HANDLER_ID,
    FLUNK_OP,
    FaridehsFireballIntent,
    FlunkIntent,
    legal_faridehs_fireball_target_refs,
    legal_flunk_target_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single object ref response for '{field_name}', got {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# Farideh's Fireball
# ---------------------------------------------------------------------------

class FaridehsFireballChoiceHandler:
    handler_id: str = FARIDEHS_FIREBALL_HANDLER_ID
    operation: str = FARIDEHS_FIREBALL_OP
    capability: str = FARIDEHS_FIREBALL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115", "CR 120", "CR 608.2", "CR 706")
    capability_dependencies: tuple[str, ...] = (FARIDEHS_FIREBALL_CAPABILITY,)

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
        legal_refs = legal_faridehs_fireball_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_or_planeswalker_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Farideh's Fireball: Choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "operation": FARIDEHS_FIREBALL_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": FARIDEHS_FIREBALL_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
            preparation_intents=(),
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
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_ref = _extract_ref(response, "target_ref")
        legal_refs = legal_faridehs_fireball_target_refs(host_or_query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target_ref '{target_ref}' for Farideh's Fireball."
            )
        intent = FaridehsFireballIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# Flunk
# ---------------------------------------------------------------------------

class FlunkChoiceHandler:
    handler_id: str = FLUNK_HANDLER_ID
    operation: str = FLUNK_OP
    capability: str = FLUNK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.1b", "CR 115", "CR 608.2", "CR 611", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (FLUNK_CAPABILITY,)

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
        legal_refs = legal_flunk_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Flunk: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "operation": FLUNK_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": FLUNK_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
            preparation_intents=(),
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
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_ref = _extract_ref(response, "target_ref")
        legal_refs = legal_flunk_target_refs(host_or_query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target_ref '{target_ref}' for Flunk."
            )
        intent = FlunkIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B7_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    FaridehsFireballChoiceHandler(),
    FlunkChoiceHandler(),
)
