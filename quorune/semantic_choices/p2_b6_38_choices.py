"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-278``
(``p2-b6-38``).

Tiller of Flesh:
1. ``TillerOfFleshChoiceHandler`` — Mandatory triggered ability that executes
   ``incubate 2`` when you cast a spell targeting one or more permanents.

Angelic Intervention:
2. ``AngelicInterventionChoiceHandler`` — Chooses a target creature or
   planeswalker you control on the battlefield (or continues directly to the
   protection quality choice if ``target_ref`` is already bound).
3. ``AngelicInterventionQualityChoiceHandler`` — Chooses ``colorless`` or one
   of the five colors (``white``, ``blue``, ``black``, ``red``, ``green``),
   then emits ``AngelicInterventionApplyIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_38_runtime import (
    ANGELIC_INTERVENTION_CAPABILITY,
    ANGELIC_INTERVENTION_HANDLER_ID,
    ANGELIC_INTERVENTION_NAME,
    ANGELIC_INTERVENTION_OP,
    ANGELIC_INTERVENTION_QUALITY_HANDLER_ID,
    ANGELIC_INTERVENTION_QUALITY_OP,
    ANGELIC_PROTECTION_QUALITIES,
    TILLER_OF_FLESH_CAPABILITY,
    TILLER_OF_FLESH_DEFAULT_AMOUNT,
    TILLER_OF_FLESH_HANDLER_ID,
    TILLER_OF_FLESH_NAME,
    TILLER_OF_FLESH_OP,
    AngelicInterventionApplyIntent,
    TillerOfFleshIncubateIntent,
    extract_spell_target_idents,
    legal_angelic_intervention_targets,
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "quality", "color"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(f"Expected scalar response for {field_name!r}, got {response!r}")


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        val = response.get(field_name)
        if isinstance(val, str):
            return val
        if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
            return val[0]
        for key in ("refs", "selected_refs", "value"):
            alt = response.get(key)
            if isinstance(alt, str):
                return alt
            if isinstance(alt, (list, tuple)) and len(alt) == 1 and isinstance(alt[0], str):
                return alt[0]
    raise SemanticChoiceError(f"Expected single object ref for {field_name!r}, got {response!r}")


@dataclass(frozen=True, slots=True)
class TillerOfFleshChoiceHandler:
    operation: str = TILLER_OF_FLESH_OP
    capability: str = TILLER_OF_FLESH_CAPABILITY
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (TILLER_OF_FLESH_CAPABILITY,)
    handler_id: str = TILLER_OF_FLESH_HANDLER_ID
    rule_references: tuple[str, ...] = ("CR 603.1", "CR 701.53a")

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        amount = int(effect.get("amount", TILLER_OF_FLESH_DEFAULT_AMOUNT))
        trigger_spell_ref = str(effect.get("trigger_spell_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            preparation_intents=(
                TillerOfFleshIncubateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    amount=amount,
                    trigger_spell_ref=trigger_spell_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TILLER_OF_FLESH_NAME}: mandatory incubate {amount}",
            ),
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(f"{TILLER_OF_FLESH_NAME} has no interactive choice to complete")


@dataclass(frozen=True, slots=True)
class AngelicInterventionChoiceHandler:
    operation: str = ANGELIC_INTERVENTION_OP
    capability: str = ANGELIC_INTERVENTION_CAPABILITY
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (ANGELIC_INTERVENTION_CAPABILITY,)
    handler_id: str = ANGELIC_INTERVENTION_HANDLER_ID
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 702.16")

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_angelic_intervention_targets(host_or_query, controller)

        preset_target = str(effect.get("target_ref") or "")
        if not preset_target:
            idents = extract_spell_target_idents(item)
            if idents:
                preset_target = idents[0]

        if preset_target:
            next_effect = FrozenMap(
                {
                    "op": ANGELIC_INTERVENTION_QUALITY_OP,
                    "p2_b6_38_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": preset_target,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{ANGELIC_INTERVENTION_NAME}: target already selected",
                    prepend_effects=(next_effect,),
                ),
                continuation_effect=FrozenMap({}),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{ANGELIC_INTERVENTION_NAME}: no legal creature or planeswalker target",
                ),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{ANGELIC_INTERVENTION_NAME}: choose target creature or planeswalker you control",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ANGELIC_INTERVENTION_OP,
                    "p2_b6_38_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal target for {ANGELIC_INTERVENTION_NAME}: {target_ref!r}")
        next_effect = FrozenMap(
            {
                "op": ANGELIC_INTERVENTION_QUALITY_OP,
                "p2_b6_38_version": 1,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True, slots=True)
class AngelicInterventionQualityChoiceHandler:
    operation: str = ANGELIC_INTERVENTION_QUALITY_OP
    capability: str = ANGELIC_INTERVENTION_CAPABILITY
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (ANGELIC_INTERVENTION_CAPABILITY,)
    handler_id: str = ANGELIC_INTERVENTION_QUALITY_HANDLER_ID
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 702.16")

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        request = SemanticChoiceRequest(
            prompt=f"{ANGELIC_INTERVENTION_NAME}: choose colorless or a color for protection",
            choice=ScalarChoice(
                field_name="protection_quality",
                legal_values=ANGELIC_PROTECTION_QUALITIES,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ANGELIC_INTERVENTION_QUALITY_OP,
                    "p2_b6_38_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        quality = _extract_scalar(response, "protection_quality").strip().lower()
        if quality not in ANGELIC_PROTECTION_QUALITIES:
            raise SemanticChoiceError(
                f"Illegal protection quality for {ANGELIC_INTERVENTION_NAME}: {quality!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                AngelicInterventionApplyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    protection_quality=quality,
                ),
            ),
        )


P2_B6_38_CHOICE_HANDLERS = (
    TillerOfFleshChoiceHandler(),
    AngelicInterventionChoiceHandler(),
    AngelicInterventionQualityChoiceHandler(),
)
