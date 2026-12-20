"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-310``
(``p2-b7-10``).

1. ``EmergentSequenceChoiceHandler`` — Searches the controller's library for a
   basic land card (fail-to-find legal), puts it onto the battlefield tapped,
   shuffles, animates it into a 0/0 green and blue Fractal creature that's
   still a land, and places +1/+1 counters equal to the number of lands that
   entered under the controller's control this turn.
2. ``ExponentialGrowthChoiceHandler`` — Chooses a target creature on the
   battlefield and doubles its power X times until end of turn.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_10_runtime import (
    EMERGENT_SEQUENCE_CAPABILITY,
    EMERGENT_SEQUENCE_HANDLER_ID,
    EMERGENT_SEQUENCE_NAME,
    EMERGENT_SEQUENCE_OP,
    EXPONENTIAL_GROWTH_CAPABILITY,
    EXPONENTIAL_GROWTH_HANDLER_ID,
    EXPONENTIAL_GROWTH_NAME,
    EXPONENTIAL_GROWTH_OP,
    EmergentSequenceResolveIntent,
    ExponentialGrowthResolveIntent,
    _legal_basic_land_library_refs,
    _legal_creature_battlefield_refs,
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


def _extract_optional_single_ref(response: Any, field_name: str) -> str | None:
    if response is None or response == "" or response == [] or response == ():
        return None
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "target_ref", "ref", "value", "choice"):
            if key in response:
                val = response[key]
                if val is None or val == "" or val == [] or val == ():
                    return None
                if isinstance(val, str):
                    return val
                if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                    return val[0]
        return None
    return _extract_single_ref(response, field_name)


def _resolve_x_value(item: Any, effect: Mapping[str, Any]) -> int:
    for candidate in (
        effect.get("x_value"),
        getattr(item, "x_value", None),
        (getattr(item, "context", None) or {}).get("x_value")
        if isinstance(getattr(item, "context", None), Mapping)
        else None,
    ):
        if isinstance(candidate, int) and not isinstance(candidate, bool):
            return max(0, candidate)
    return 0


class EmergentSequenceChoiceHandler:
    handler_id: str = EMERGENT_SEQUENCE_HANDLER_ID
    operation: str = EMERGENT_SEQUENCE_OP
    capability: str = EMERGENT_SEQUENCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1",
        "CR 205.1b",
        "CR 208.3",
        "CR 400.7",
        "CR 608.2",
        "CR 701.19",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (EMERGENT_SEQUENCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_basic_land_library_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_basic_land_in_library"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    EmergentSequenceResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_ref=None,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{EMERGENT_SEQUENCE_NAME}: choose up to one basic land card from your library.",
            choice=ObjectChoice(
                field_name="selected_ref",
                zones=("library",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EMERGENT_SEQUENCE_NAME,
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
        selected_ref = _extract_optional_single_ref(response, "selected_ref")
        if selected_ref is not None and selected_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal basic land selection for {EMERGENT_SEQUENCE_NAME}: {selected_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                EmergentSequenceResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selected_ref=selected_ref,
                ),
            ),
        )


class ExponentialGrowthChoiceHandler:
    handler_id: str = EXPONENTIAL_GROWTH_HANDLER_ID
    operation: str = EXPONENTIAL_GROWTH_OP
    capability: str = EXPONENTIAL_GROWTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 115.1",
        "CR 400.7",
        "CR 608.2",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (EXPONENTIAL_GROWTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _resolve_x_value(item, effect)
        legal_refs = _legal_creature_battlefield_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{EXPONENTIAL_GROWTH_NAME}: choose target creature (X={x_value}).",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EXPONENTIAL_GROWTH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "x_value": x_value}),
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
        x_value = _resolve_x_value(item, effect)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {EXPONENTIAL_GROWTH_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ExponentialGrowthResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    x_value=x_value,
                ),
            ),
        )


P2_B7_10_CHOICE_HANDLERS: tuple[Any, ...] = (
    EmergentSequenceChoiceHandler(),
    ExponentialGrowthChoiceHandler(),
)
