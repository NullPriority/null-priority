"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-294``
(``p2-b6-54``).

1. ``TriskaidekaphobiaChoiceHandler`` — Modal upkeep trigger choice between
   ``"gain_1"`` and ``"lose_1"``. Each player with exactly 13 life loses the
   game, then each remaining player gains 1 life or loses 1 life.
2. ``TawnossTinkeringChoiceHandler`` — Targets an artifact, creature, or land
   you control. On resolution, puts two +1/+1 counters on it, untaps it, and
   if it isn't a creature, it becomes a 0/0 creature in addition to its other
   types.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_54_runtime import (
    TAWNOSS_CAPABILITY,
    TAWNOSS_HANDLER_ID,
    TAWNOSS_NAME,
    TAWNOSS_OP,
    TRISKAIDEKAPHOBIA_CAPABILITY,
    TRISKAIDEKAPHOBIA_HANDLER_ID,
    TRISKAIDEKAPHOBIA_MODES,
    TRISKAIDEKAPHOBIA_NAME,
    TRISKAIDEKAPHOBIA_OP,
    TawnossTinkeringIntent,
    TriskaidekaphobiaIntent,
    legal_tawnoss_tinkering_targets,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode"):
            if key in response:
                return _extract_scalar_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected scalar value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class TriskaidekaphobiaChoiceHandler:
    handler_id: str = TRISKAIDEKAPHOBIA_HANDLER_ID
    operation: str = TRISKAIDEKAPHOBIA_OP
    capability: str = TRISKAIDEKAPHOBIA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 104.3b",
        "CR 119.3",
        "CR 119.4",
        "CR 603.3",
        "CR 608.2c",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (TRISKAIDEKAPHOBIA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=(
                f"{TRISKAIDEKAPHOBIA_NAME}: Choose one — "
                "gain_1 (each player with 13 life loses, then each player gains 1 life) or "
                "lose_1 (each player with 13 life loses, then each player loses 1 life)."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=TRISKAIDEKAPHOBIA_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRISKAIDEKAPHOBIA_NAME,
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
        mode = _extract_scalar_value(response, "mode")
        if mode not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal mode for {TRISKAIDEKAPHOBIA_NAME}: {mode!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TriskaidekaphobiaIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=mode,
                ),
            ),
        )


@dataclass(frozen=True)
class TawnossTinkeringChoiceHandler:
    handler_id: str = TAWNOSS_HANDLER_ID
    operation: str = TAWNOSS_OP
    capability: str = TAWNOSS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 122.1a",
        "CR 205.1b",
        "CR 608.2",
        "CR 613.4",
        "CR 701.21b",
    )
    capability_dependencies: tuple[str, ...] = (TAWNOSS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_tawnoss_tinkering_targets(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_controlled_artifact_creature_or_land"
                ),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TAWNOSS_NAME}: Choose target artifact, creature, or land you control.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TAWNOSS_NAME,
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
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {TAWNOSS_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TawnossTinkeringIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    counters=2,
                ),
            ),
        )


P2_B6_54_CHOICE_HANDLERS = (
    TriskaidekaphobiaChoiceHandler(),
    TawnossTinkeringChoiceHandler(),
)
