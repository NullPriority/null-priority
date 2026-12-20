"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-273``
(``p2-b6-33``).

1. ``UglukDiesChoiceHandler`` — Emits ``UglukDiesIntent`` to put one +1/+1
   counter on Uglúk of the White Hand when another creature you control dies,
   or two +1/+1 counters instead if that creature was a Goblin or Orc.
2. ``YouCannotPassChoiceHandler`` — Targets a battlefield creature that blocked
   or was blocked by a legendary creature this turn and emits
   ``YouCannotPassIntent`` to destroy it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_static_control_05_runtime import (
    UGLUK_CAPABILITY,
    UGLUK_HANDLER_ID,
    UGLUK_NAME,
    UGLUK_OP,
    YOU_CANNOT_PASS_CAPABILITY,
    YOU_CANNOT_PASS_HANDLER_ID,
    YOU_CANNOT_PASS_NAME,
    YOU_CANNOT_PASS_OP,
    UglukDiesIntent,
    YouCannotPassIntent,
    _card_by_object_id_or_ref,
    _card_type_line,
    _current_turn_sequence,
    _is_goblin_or_orc_type_line,
    legal_you_cannot_pass_targets,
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
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "ref", "value", "choice"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
                if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                    return val[0]
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    raise SemanticChoiceError(f"Expected single ref for {field_name}, got {type(response).__name__}")


@dataclass(frozen=True)
class UglukDiesChoiceHandler:
    handler_id: str = UGLUK_HANDLER_ID
    operation: str = UGLUK_OP
    capability: str = UGLUK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 205.3m",
        "CR 603.2",
        "CR 608.2",
        "CR 700.4",
    )
    capability_dependencies: tuple[str, ...] = (UGLUK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        dying_ref = str(effect.get("dying_ref") or "")
        dying_tl = str(effect.get("dying_type_line") or "")
        if not dying_tl and dying_ref:
            dying_card = _card_by_object_id_or_ref(host_or_query, dying_ref)
            if dying_card is not None:
                dying_tl = _card_type_line(host_or_query, dying_card)
        is_bonus = _is_goblin_or_orc_type_line(dying_tl)
        counter_count = 2 if is_bonus else 1

        request = SemanticChoiceRequest(
            prompt=f"{UGLUK_NAME}: Put {counter_count} +1/+1 counter(s) on {UGLUK_NAME}.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": UGLUK_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "dying_ref": dying_ref,
                    "is_goblin_or_orc": is_bonus,
                    "counter_count": counter_count,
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
        dying_ref = str(effect.get("dying_ref") or "")
        dying_controller = str(effect.get("dying_controller") or "")
        dying_tl = str(effect.get("dying_type_line") or "")
        if not dying_tl and dying_ref:
            dying_card = _card_by_object_id_or_ref(host_or_query, dying_ref)
            if dying_card is not None:
                dying_tl = _card_type_line(host_or_query, dying_card)
        is_bonus = _is_goblin_or_orc_type_line(dying_tl)
        counter_count = 2 if is_bonus else 1
        return SemanticChoiceCompletion(
            intents=(
                UglukDiesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    dying_ref=dying_ref,
                    dying_type_line=dying_tl,
                    dying_controller=dying_controller,
                    counter_count=counter_count,
                ),
            )
        )


@dataclass(frozen=True)
class YouCannotPassChoiceHandler:
    handler_id: str = YOU_CANNOT_PASS_HANDLER_ID
    operation: str = YOU_CANNOT_PASS_OP
    capability: str = YOU_CANNOT_PASS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 509.1", "CR 608.2b", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (YOU_CANNOT_PASS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _current_turn_sequence(host_or_query)
        legal_refs = legal_you_cannot_pass_targets(host_or_query, turn_seq)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{YOU_CANNOT_PASS_NAME}: Choose target creature that blocked or was blocked by a legendary creature this turn.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": YOU_CANNOT_PASS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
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
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_you_cannot_pass_targets(host_or_query, turn_seq))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target ref for {YOU_CANNOT_PASS_NAME}: {target_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                YouCannotPassIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    turn_sequence=turn_seq,
                ),
            )
        )


P2_B6_33_CHOICE_HANDLERS: tuple[Any, ...] = (
    UglukDiesChoiceHandler(),
    YouCannotPassChoiceHandler(),
)
