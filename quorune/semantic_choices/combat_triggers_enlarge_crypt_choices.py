"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-283``
(``p2-b6-43``).

1. ``EnlargeChoiceHandler`` — Targets any creature on the battlefield; grants
   +7/+7, trample, and a "must be blocked this turn if able" requirement until
   end of turn.
2. ``CryptRatsChoiceHandler`` — Chooses X (spend only black mana on X); deals
   X damage to each creature and each player.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_enlarge_crypt_runtime import (
    CRYPT_RATS_CAPABILITY,
    CRYPT_RATS_HANDLER_ID,
    CRYPT_RATS_NAME,
    CRYPT_RATS_OP,
    ENLARGE_CAPABILITY,
    ENLARGE_HANDLER_ID,
    ENLARGE_NAME,
    ENLARGE_OP,
    CryptRatsIntent,
    EnlargeIntent,
    _current_turn_sequence,
    available_black_mana,
    legal_enlarge_targets,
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


def _extract_x_value(response: Any) -> int:
    raw: Any = response
    if isinstance(response, Mapping):
        for key in ("x_value", "x", "value", "choice"):
            if key in response:
                raw = response[key]
                break
        else:
            raise SemanticChoiceError(f"Missing x_value in response: {dict(response)}")
    if isinstance(raw, bool):
        raise SemanticChoiceError(f"Invalid boolean X value for Crypt Rats: {raw!r}")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip())
    raise SemanticChoiceError(f"Unsupported X value for Crypt Rats: {raw!r}")


@dataclass(frozen=True)
class EnlargeChoiceHandler:
    handler_id: str = ENLARGE_HANDLER_ID
    operation: str = ENLARGE_OP
    capability: str = ENLARGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 509.1c", "CR 608.2", "CR 613.1f", "CR 613.4c", "CR 702.19")
    capability_dependencies: tuple[str, ...] = (ENLARGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_enlarge_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ENLARGE_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(targets)),
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": ENLARGE_NAME,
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
        legal = set(legal_enlarge_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Enlarge target: {target_ref}")
        turn_seq = _current_turn_sequence(host_or_query)
        intent = EnlargeIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class CryptRatsChoiceHandler:
    handler_id: str = CRYPT_RATS_HANDLER_ID
    operation: str = CRYPT_RATS_OP
    capability: str = CRYPT_RATS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3a", "CR 120.3", "CR 602.2", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (CRYPT_RATS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        max_x = available_black_mana(host_or_query, controller)
        legal_values = tuple(str(i) for i in range(max_x + 1))
        request = SemanticChoiceRequest(
            prompt=f"{CRYPT_RATS_NAME}: Choose X (spend only black mana on X).",
            choice=ScalarChoice(
                field_name="x_value",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CRYPT_RATS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "available_black_mana": max_x,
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
        x_value = _extract_x_value(response)
        max_x = available_black_mana(host_or_query, controller)
        if x_value < 0 or x_value > max_x:
            raise SemanticChoiceError(
                f"Illegal X={x_value} for Crypt Rats: only {max_x} black mana available"
            )
        intent = CryptRatsIntent(
            controller=controller,
            source_ref=source_ref,
            x_value=x_value,
            pay_mana=True,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_43_CHOICE_HANDLERS: tuple[Any, ...] = (
    EnlargeChoiceHandler(),
    CryptRatsChoiceHandler(),
)
