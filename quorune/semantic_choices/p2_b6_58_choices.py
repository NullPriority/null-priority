"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-298``
(``p2-b6-58``).

1. ``CaseTheJointChoiceHandler`` — Auto-continues to draw two cards and
   privately look at the top card of each player's library.
2. ``DeathbonnetSproutUpkeepHandler`` — Auto-continues to mill a card and
   transform Deathbonnet Sprout into Deathbonnet Hulk if controller has three
   or more creature cards in their graveyard.
3. ``DeathbonnetHulkUpkeepHandler`` — Optional choice to exile a card from
   any graveyard; exiling a creature card puts a +1/+1 counter on this
   creature.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_58_runtime import (
    CASE_THE_JOINT_CAPABILITY,
    CASE_THE_JOINT_DRAW_COUNT,
    CASE_THE_JOINT_HANDLER_ID,
    CASE_THE_JOINT_NAME,
    CASE_THE_JOINT_OP,
    DEATHBONNET_BACK_FACE,
    DEATHBONNET_FRONT_FACE,
    DEATHBONNET_HULK_CAPABILITY,
    DEATHBONNET_HULK_HANDLER_ID,
    DEATHBONNET_HULK_OP,
    DEATHBONNET_SPROUT_CAPABILITY,
    DEATHBONNET_SPROUT_HANDLER_ID,
    DEATHBONNET_SPROUT_OP,
    CaseTheJointIntent,
    DeathbonnetHulkUpkeepIntent,
    DeathbonnetSproutUpkeepIntent,
    _graveyard_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        if response.lower() in ("", "none", "decline"):
            return ""
        return response
    if isinstance(response, (list, tuple)):
        if not response:
            return ""
        if len(response) > 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected at most one ref string for '{field_name}'"
            )
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Expected optional ref response for '{field_name}', got {type(response).__name__}"
    )


class CaseTheJointChoiceHandler:
    handler_id: str = CASE_THE_JOINT_HANDLER_ID
    operation: str = CASE_THE_JOINT_OP
    capability: str = CASE_THE_JOINT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 401.2",
        "CR 401.3",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (CASE_THE_JOINT_CAPABILITY,)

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
        intent = CaseTheJointIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            draw_count=CASE_THE_JOINT_DRAW_COUNT,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="case_the_joint_auto_resolve"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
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
        return SemanticChoiceCompletion(
            intents=(
                CaseTheJointIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    draw_count=CASE_THE_JOINT_DRAW_COUNT,
                ),
            ),
            prepend_effects=(),
        )


class DeathbonnetSproutUpkeepHandler:
    handler_id: str = DEATHBONNET_SPROUT_HANDLER_ID
    operation: str = DEATHBONNET_SPROUT_OP
    capability: str = DEATHBONNET_SPROUT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 503.1",
        "CR 603.1",
        "CR 701.13",
        "CR 701.28",
        "CR 712.14",
    )
    capability_dependencies: tuple[str, ...] = (DEATHBONNET_SPROUT_CAPABILITY,)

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
        intent = DeathbonnetSproutUpkeepIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="deathbonnet_sprout_upkeep_auto_resolve"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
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
        return SemanticChoiceCompletion(
            intents=(
                DeathbonnetSproutUpkeepIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
            prepend_effects=(),
        )


class DeathbonnetHulkUpkeepHandler:
    handler_id: str = DEATHBONNET_HULK_HANDLER_ID
    operation: str = DEATHBONNET_HULK_OP
    capability: str = DEATHBONNET_HULK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 400.7",
        "CR 503.1",
        "CR 603.1",
        "CR 608.2h",
        "CR 701.10",
    )
    capability_dependencies: tuple[str, ...] = (DEATHBONNET_HULK_CAPABILITY,)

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
        legal_refs = _graveyard_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_in_graveyards"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DeathbonnetHulkUpkeepIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref="",
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEATHBONNET_BACK_FACE}: You may exile a card from a graveyard. "
                "If a creature card is exiled this way, put a +1/+1 counter on this creature."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEATHBONNET_BACK_FACE,
                    "front_face": DEATHBONNET_FRONT_FACE,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap({}),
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
        chosen_ref = _extract_optional_ref(response, "target_ref")
        if chosen_ref:
            legal_refs = _graveyard_refs(host_or_query)
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Chosen card ref {chosen_ref!r} is not in any graveyard"
                )
        return SemanticChoiceCompletion(
            intents=(
                DeathbonnetHulkUpkeepIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_ref=chosen_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_58_CHOICE_HANDLERS: tuple[Any, ...] = (
    CaseTheJointChoiceHandler(),
    DeathbonnetSproutUpkeepHandler(),
    DeathbonnetHulkUpkeepHandler(),
)

__all__ = [
    "CASE_THE_JOINT_NAME",
    "CaseTheJointChoiceHandler",
    "DeathbonnetHulkUpkeepHandler",
    "DeathbonnetSproutUpkeepHandler",
    "P2_B6_58_CHOICE_HANDLERS",
]
