"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-301``
(``p2-b7-01``).

1. ``TaintedIndulgenceChoiceHandler`` — Draws two cards via
   ``TaintedIndulgenceDrawIntent`` and prepends the conditional discard step.
2. ``TaintedIndulgenceDiscardChoiceHandler`` — Skips discard if the controller
   has five or more distinct mana values among cards in their graveyard (or an
   empty hand); otherwise requires discarding exactly one card from hand.
3. ``TakeToTheStreetsChoiceHandler`` — Gives creatures you control +2/+2 until
   end of turn, and Citizens you control an additional +1/+1 (+3/+3 total) and
   vigilance until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_combat_triggers_18_runtime import (
    TAINTED_INDULGENCE_CAPABILITY,
    TAINTED_INDULGENCE_DISCARD_HANDLER_ID,
    TAINTED_INDULGENCE_DISCARD_OP,
    TAINTED_INDULGENCE_HANDLER_ID,
    TAINTED_INDULGENCE_MV_THRESHOLD,
    TAINTED_INDULGENCE_NAME,
    TAINTED_INDULGENCE_OP,
    TAKE_TO_THE_STREETS_CAPABILITY,
    TAKE_TO_THE_STREETS_HANDLER_ID,
    TAKE_TO_THE_STREETS_NAME,
    TAKE_TO_THE_STREETS_OP,
    TaintedIndulgenceDiscardIntent,
    TaintedIndulgenceDrawIntent,
    TakeToTheStreetsIntent,
    _current_turn_sequence,
    distinct_graveyard_mana_values,
    legal_hand_cards,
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
        for key in (field_name, "discard_ref", "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class TaintedIndulgenceChoiceHandler:
    handler_id: str = TAINTED_INDULGENCE_HANDLER_ID
    operation: str = TAINTED_INDULGENCE_OP
    capability: str = TAINTED_INDULGENCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 202.3",
        "CR 608.2",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (TAINTED_INDULGENCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{TAINTED_INDULGENCE_NAME}: Draw two cards.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TAINTED_INDULGENCE_NAME,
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
        next_effect = FrozenMap(
            {
                "op": TAINTED_INDULGENCE_DISCARD_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                TaintedIndulgenceDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    count=2,
                ),
            ),
            prepend_effects=(next_effect,),
        )


@dataclass(frozen=True)
class TaintedIndulgenceDiscardChoiceHandler:
    handler_id: str = TAINTED_INDULGENCE_DISCARD_HANDLER_ID
    operation: str = TAINTED_INDULGENCE_DISCARD_OP
    capability: str = TAINTED_INDULGENCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 202.3",
        "CR 608.2",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (TAINTED_INDULGENCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        distinct_mvs = distinct_graveyard_mana_values(host_or_query, controller)
        if len(distinct_mvs) >= TAINTED_INDULGENCE_MV_THRESHOLD:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="five_or_more_mana_values_in_graveyard"),
                continuation_effect=FrozenMap({}),
            )
        hand_refs = legal_hand_cards(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand_no_discard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{TAINTED_INDULGENCE_NAME}: Discard a card "
                f"({len(distinct_mvs)} of {TAINTED_INDULGENCE_MV_THRESHOLD} distinct mana values in graveyard)."
            ),
            choice=ObjectChoice(
                field_name="discard_ref",
                zones=("hand",),
                legal_refs=hand_refs,
                minimum=1,
                maximum=min(1, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TAINTED_INDULGENCE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "distinct_mv_count": len(distinct_mvs),
                    "threshold": TAINTED_INDULGENCE_MV_THRESHOLD,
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
        discard_ref = _extract_single_ref(response, "discard_ref")
        if discard_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard choice for {TAINTED_INDULGENCE_NAME}: {discard_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TaintedIndulgenceDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    discard_ref=discard_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class TakeToTheStreetsChoiceHandler:
    handler_id: str = TAKE_TO_THE_STREETS_HANDLER_ID
    operation: str = TAKE_TO_THE_STREETS_OP
    capability: str = TAKE_TO_THE_STREETS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2",
        "CR 611.2c",
        "CR 613.1f",
        "CR 613.4c",
        "CR 702.20",
    )
    capability_dependencies: tuple[str, ...] = (TAKE_TO_THE_STREETS_CAPABILITY,)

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
                f"{TAKE_TO_THE_STREETS_NAME}: Creatures you control get +2/+2 until end of turn. "
                "Citizens you control get an additional +1/+1 and gain vigilance until end of turn."
            ),
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TAKE_TO_THE_STREETS_NAME,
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
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                TakeToTheStreetsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
        )


P2_B7_01_CHOICE_HANDLERS = (
    TaintedIndulgenceChoiceHandler(),
    TaintedIndulgenceDiscardChoiceHandler(),
    TakeToTheStreetsChoiceHandler(),
)
