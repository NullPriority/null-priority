"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-288``
(``p2-b6-48``).

1. ``GoblinPsychopathCoinFlipHandler`` — Resolves the coin flip outcome
   (``win`` or ``lose``) when Goblin Psychopath attacks or blocks. Losing the
   flip arms a CR 614.1a one-shot combat damage replacement shield for this
   object instance and turn.
2. ``InterpretTheSignsChoiceHandler`` — Performs Scry 3 from the top of the
   controller's library (choosing which cards go to the bottom and optional
   order for the remaining top cards), then reveals the top card and draws
   cards equal to its mana value.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_48_runtime import (
    GOBLIN_CAPABILITY,
    GOBLIN_COIN_OUTCOMES,
    GOBLIN_HANDLER_ID,
    GOBLIN_NAME,
    GOBLIN_OP,
    INTERPRET_CAPABILITY,
    INTERPRET_HANDLER_ID,
    INTERPRET_NAME,
    INTERPRET_OP,
    INTERPRET_SCRY_COUNT,
    GoblinPsychopathCoinFlipIntent,
    InterpretTheSignsRevealDrawIntent,
    InterpretTheSignsScryIntent,
    _library_top_refs,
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
        for key in (field_name, "value", "choice", "outcome"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "none", "decline"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


class GoblinPsychopathCoinFlipHandler:
    handler_id: str = GOBLIN_HANDLER_ID
    operation: str = GOBLIN_OP
    capability: str = GOBLIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 614.1a", "CR 705.1")
    capability_dependencies: tuple[str, ...] = (GOBLIN_CAPABILITY,)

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
        request = SemanticChoiceRequest(
            prompt=f"{GOBLIN_NAME}: flip a coin (win or lose).",
            choice=ScalarChoice(
                field_name="outcome",
                legal_values=GOBLIN_COIN_OUTCOMES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOBLIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        outcome = _extract_scalar(response, "outcome").strip().lower()
        if outcome not in GOBLIN_COIN_OUTCOMES:
            raise SemanticChoiceError(
                f"Illegal coin flip outcome for {GOBLIN_NAME}: {outcome!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                GoblinPsychopathCoinFlipIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    outcome=outcome,
                ),
            ),
        )


class InterpretTheSignsChoiceHandler:
    handler_id: str = INTERPRET_HANDLER_ID
    operation: str = INTERPRET_OP
    capability: str = INTERPRET_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 202.3", "CR 608.2", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (INTERPRET_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        top_refs = _library_top_refs(host_or_query, controller, INTERPRET_SCRY_COUNT)
        if not top_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="library_empty"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{INTERPRET_NAME}: scry {len(top_refs)} — choose cards to put on the bottom of your library.",
            choice=ObjectChoice(
                field_name="bottom_refs",
                zones=("library",),
                legal_refs=top_refs,
                minimum=0,
                maximum=min(len(top_refs), len(top_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": INTERPRET_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": len(top_refs),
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
        legal_refs = request.choice.legal_refs
        bottom_refs = _extract_multi_refs(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(f"Duplicate scry bottom refs: {bottom_refs!r}")
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal scry bottom ref for {INTERPRET_NAME}: {ref!r}"
                )
        top_order: tuple[str, ...] = ()
        if isinstance(response, Mapping) and "top_order" in response:
            top_order = _extract_multi_refs(response["top_order"], "top_order")
            if len(set(top_order)) != len(top_order):
                raise SemanticChoiceError(f"Duplicate scry top_order refs: {top_order!r}")
            for ref in top_order:
                if ref not in legal_refs or ref in bottom_refs:
                    raise SemanticChoiceError(
                        f"Illegal scry top_order ref for {INTERPRET_NAME}: {ref!r}"
                    )
        return SemanticChoiceCompletion(
            intents=(
                InterpretTheSignsScryIntent(
                    controller=controller,
                    source_ref=source_ref,
                    bottom_refs=bottom_refs,
                    top_order=top_order,
                ),
                InterpretTheSignsRevealDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            ),
        )


P2_B6_48_CHOICE_HANDLERS = (
    GoblinPsychopathCoinFlipHandler(),
    InterpretTheSignsChoiceHandler(),
)
