"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-325``
(``p2-b7-25``).

1. ``FlamesOfTheRazeBoarChoiceHandler`` — Selects a target creature an opponent
   controls, deals 4 damage to it, and if the controller controls a creature
   with power 4 or greater, deals 2 damage to each other creature that player
   controls.
2. ``HomingLightningChoiceHandler`` — Selects a target creature and deals 4
   damage to it and each other creature on the battlefield with the same name.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_25_runtime import (
    FLAMES_OF_THE_RAZE_BOAR_CAPABILITY,
    FLAMES_OF_THE_RAZE_BOAR_HANDLER_ID,
    FLAMES_OF_THE_RAZE_BOAR_NAME,
    FLAMES_OF_THE_RAZE_BOAR_OP,
    HOMING_LIGHTNING_CAPABILITY,
    HOMING_LIGHTNING_HANDLER_ID,
    HOMING_LIGHTNING_NAME,
    HOMING_LIGHTNING_OP,
    FlamesOfTheRazeBoarResolveIntent,
    HomingLightningResolveIntent,
    _legal_creature_refs,
    _legal_opponent_creature_refs,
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
    if isinstance(response, (list, tuple)):
        if len(response) != 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected single ref for '{field_name}', got {response!r}"
            )
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_single_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected single ref response for '{field_name}', got {type(response).__name__}"
    )


class FlamesOfTheRazeBoarChoiceHandler:
    handler_id: str = FLAMES_OF_THE_RAZE_BOAR_HANDLER_ID
    operation: str = FLAMES_OF_THE_RAZE_BOAR_OP
    capability: str = FLAMES_OF_THE_RAZE_BOAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1a", "CR 120.3", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (FLAMES_OF_THE_RAZE_BOAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_opponent_creature_refs(host_or_query, controller)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref

        prebound = effect.get("target_ref")
        if isinstance(prebound, str) and prebound and prebound in legal_refs:
            cont["target_ref"] = prebound
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_prebound"),
                continuation_effect=FrozenMap(cont),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=f"{FLAMES_OF_THE_RAZE_BOAR_NAME}: choose target creature an opponent controls.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FLAMES_OF_THE_RAZE_BOAR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if request is None:
            target_ref = str(effect.get("target_ref") or "")
            return SemanticChoiceCompletion(
                intents=(
                    FlamesOfTheRazeBoarResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target ref for {FLAMES_OF_THE_RAZE_BOAR_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FlamesOfTheRazeBoarResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


class HomingLightningChoiceHandler:
    handler_id: str = HOMING_LIGHTNING_HANDLER_ID
    operation: str = HOMING_LIGHTNING_OP
    capability: str = HOMING_LIGHTNING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1a", "CR 120.3", "CR 201.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (HOMING_LIGHTNING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_creature_refs(host_or_query, controller)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref

        prebound = effect.get("target_ref")
        if isinstance(prebound, str) and prebound and prebound in legal_refs:
            cont["target_ref"] = prebound
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_prebound"),
                continuation_effect=FrozenMap(cont),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=f"{HOMING_LIGHTNING_NAME}: choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": HOMING_LIGHTNING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if request is None:
            target_ref = str(effect.get("target_ref") or "")
            return SemanticChoiceCompletion(
                intents=(
                    HomingLightningResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target ref for {HOMING_LIGHTNING_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                HomingLightningResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_25_CHOICE_HANDLERS: tuple[Any, ...] = (
    FlamesOfTheRazeBoarChoiceHandler(),
    HomingLightningChoiceHandler(),
)
