"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-247``
(``p2-b6-07``).

1. ``PyrophobiaChoiceHandler`` — Selects target creature on the battlefield;
   deals 3 damage to it and prevents Cowards from blocking this turn.
2. ``TrueheartTwinsExertChoiceHandler`` — Offers the optional exert choice as
   Trueheart Twins attacks.
3. ``TrueheartTwinsPumpChoiceHandler`` — Auto-continues the triggered ability
   giving creatures you control +1/+0 until end of turn whenever you exert a
   creature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_static_control_08_runtime import (
    PYROPHOBIA_CAPABILITY,
    PYROPHOBIA_HANDLER_ID,
    PYROPHOBIA_NAME,
    PYROPHOBIA_OP,
    TRUEHEART_OPTION_DECLINE,
    TRUEHEART_OPTION_EXERT,
    TRUEHEART_TWINS_EXERT_CAPABILITY,
    TRUEHEART_TWINS_EXERT_HANDLER_ID,
    TRUEHEART_TWINS_EXERT_OP,
    TRUEHEART_TWINS_NAME,
    TRUEHEART_TWINS_PUMP_CAPABILITY,
    TRUEHEART_TWINS_PUMP_HANDLER_ID,
    TRUEHEART_TWINS_PUMP_OP,
    PyrophobiaIntent,
    TrueheartTwinsExertIntent,
    TrueheartTwinsPumpIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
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
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_option(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "option", "value", "choice"):
            if key in response:
                return _extract_option(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported option response: {type(response).__name__}")


@dataclass(frozen=True)
class PyrophobiaChoiceHandler:
    handler_id: str = PYROPHOBIA_HANDLER_ID
    operation: str = PYROPHOBIA_OP
    capability: str = PYROPHOBIA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 120.3", "CR 509.1b", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (PYROPHOBIA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=None,
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{PYROPHOBIA_NAME}: choose target creature to deal 3 damage to.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=creatures,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    controller_relation="any",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": PYROPHOBIA_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "legal_refs": creatures,
                    }
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_refs": creatures,
                    "turn_sequence": _current_turn_sequence(host_or_query),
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
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        legal_refs = tuple(effect.get("legal_refs") or legal_battlefield_creatures(host_or_query))
        if not legal_refs:
            return SemanticChoiceCompletion(
                intents=(
                    PyrophobiaIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(f"Illegal target creature for {PYROPHOBIA_NAME}: {target_ref!r}")
        return SemanticChoiceCompletion(
            intents=(
                PyrophobiaIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class TrueheartTwinsExertChoiceHandler:
    handler_id: str = TRUEHEART_TWINS_EXERT_HANDLER_ID
    operation: str = TRUEHEART_TWINS_EXERT_OP
    capability: str = TRUEHEART_TWINS_EXERT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 508.1", "CR 701.43")
    capability_dependencies: tuple[str, ...] = (TRUEHEART_TWINS_EXERT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_values = (TRUEHEART_OPTION_EXERT, TRUEHEART_OPTION_DECLINE)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{TRUEHEART_TWINS_NAME}: exert this creature as it attacks?",
                choice=ScalarChoice(
                    field_name="option",
                    legal_values=legal_values,
                    value_type="str",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": TRUEHEART_TWINS_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "legal_values": legal_values,
                    }
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": _current_turn_sequence(host_or_query),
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
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        option = _extract_option(response, "option")
        if option not in (TRUEHEART_OPTION_EXERT, TRUEHEART_OPTION_DECLINE):
            raise SemanticChoiceError(
                f"Illegal option for {TRUEHEART_TWINS_NAME} exert choice: {option!r}"
            )
        if option == TRUEHEART_OPTION_DECLINE:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        return SemanticChoiceCompletion(
            intents=(
                TrueheartTwinsExertIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class TrueheartTwinsPumpChoiceHandler:
    handler_id: str = TRUEHEART_TWINS_PUMP_HANDLER_ID
    operation: str = TRUEHEART_TWINS_PUMP_OP
    capability: str = TRUEHEART_TWINS_PUMP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 613.4c", "CR 701.43")
    capability_dependencies: tuple[str, ...] = (TRUEHEART_TWINS_PUMP_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        exerted_ref = str(effect.get("exerted_ref") or "")
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="trueheart_twins_pump"),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "exerted_ref": exerted_ref,
                    "turn_sequence": turn_seq,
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
        exerted_ref = str(effect.get("exerted_ref") or "")
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                TrueheartTwinsPumpIntent(
                    controller=controller,
                    source_ref=source_ref,
                    exerted_ref=exerted_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_07_CHOICE_HANDLERS = (
    PyrophobiaChoiceHandler(),
    TrueheartTwinsExertChoiceHandler(),
    TrueheartTwinsPumpChoiceHandler(),
)
