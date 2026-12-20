"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-286``
(``p2-b6-46``).

1. ``MiraculousRecoveryChoiceHandler`` — Targets a creature card in your
   graveyard, returns it to the battlefield under your control, and puts a
   +1/+1 counter on it.
2. ``ObNixilissCrueltyChoiceHandler`` — Targets a creature on the battlefield,
   gives it -5/-5 until end of turn, and installs a replacement effect that
   exiles it instead if it would die this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_46_runtime import (
    MIRACULOUS_RECOVERY_CAPABILITY,
    MIRACULOUS_RECOVERY_HANDLER_ID,
    MIRACULOUS_RECOVERY_NAME,
    MIRACULOUS_RECOVERY_OP,
    OB_NIXILISS_CRUELTY_CAPABILITY,
    OB_NIXILISS_CRUELTY_HANDLER_ID,
    OB_NIXILISS_CRUELTY_NAME,
    OB_NIXILISS_CRUELTY_OP,
    MiraculousRecoveryIntent,
    ObNixilissCrueltyIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_own_graveyard_creatures,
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
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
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
    raise SemanticChoiceError(
        f"Unsupported single-ref response: {type(response).__name__}"
    )


@dataclass(frozen=True)
class MiraculousRecoveryChoiceHandler:
    handler_id: str = MIRACULOUS_RECOVERY_HANDLER_ID
    operation: str = MIRACULOUS_RECOVERY_OP
    capability: str = MIRACULOUS_RECOVERY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 400.7", "CR 608.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (MIRACULOUS_RECOVERY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        targets = legal_own_graveyard_creatures(host_or_query, controller)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MIRACULOUS_RECOVERY_NAME}: Choose target creature card in your graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("graveyard",),
                minimum=1,
                maximum=min(1, len(targets)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIRACULOUS_RECOVERY_NAME,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_own_graveyard_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for Miraculous Recovery: {target_ref}"
            )
        intent = MiraculousRecoveryIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class ObNixilissCrueltyChoiceHandler:
    handler_id: str = OB_NIXILISS_CRUELTY_HANDLER_ID
    operation: str = OB_NIXILISS_CRUELTY_OP
    capability: str = OB_NIXILISS_CRUELTY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2b", "CR 613.4c", "CR 614.1a")
    capability_dependencies: tuple[str, ...] = (OB_NIXILISS_CRUELTY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        targets = legal_battlefield_creatures(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{OB_NIXILISS_CRUELTY_NAME}: Choose target creature.",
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
                    "card_name": OB_NIXILISS_CRUELTY_NAME,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for Ob Nixilis's Cruelty: {target_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        intent = ObNixilissCrueltyIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_46_CHOICE_HANDLERS: tuple[Any, ...] = (
    MiraculousRecoveryChoiceHandler(),
    ObNixilissCrueltyChoiceHandler(),
)
