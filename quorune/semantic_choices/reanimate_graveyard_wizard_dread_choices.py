"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-290``
(``p2-b6-50``).

1. ``WizardMentorChoiceHandler`` — Targets a battlefield creature you control.
   On resolution, returns this creature and that target to their owner's hand.
2. ``DreadSlaverChoiceHandler`` — Non-optional dies trigger: returns the
   creature dealt damage by Dread Slaver this turn from its graveyard to the
   battlefield under your control as a black Zombie in addition to its other
   colors and types.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.reanimate_graveyard_wizard_dread_runtime import (
    DREAD_SLAVER_CAPABILITY,
    DREAD_SLAVER_HANDLER_ID,
    DREAD_SLAVER_NAME,
    DREAD_SLAVER_OP,
    WIZARD_MENTOR_CAPABILITY,
    WIZARD_MENTOR_HANDLER_ID,
    WIZARD_MENTOR_NAME,
    WIZARD_MENTOR_OP,
    DreadSlaverIntent,
    WizardMentorIntent,
    _current_turn_sequence,
    legal_controlled_battlefield_creatures,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class WizardMentorChoiceHandler:
    handler_id: str = WIZARD_MENTOR_HANDLER_ID
    operation: str = WIZARD_MENTOR_OP
    capability: str = WIZARD_MENTOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 400.3", "CR 602.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (WIZARD_MENTOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_controlled_battlefield_creatures(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{WIZARD_MENTOR_NAME}: Choose target creature you control.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WIZARD_MENTOR_NAME,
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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal controlled creature target for {WIZARD_MENTOR_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                WizardMentorIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    source_object_id=source_object_id,
                ),
            ),
        )


@dataclass(frozen=True)
class DreadSlaverChoiceHandler:
    handler_id: str = DREAD_SLAVER_HANDLER_ID
    operation: str = DREAD_SLAVER_OP
    capability: str = DREAD_SLAVER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.2", "CR 608.2", "CR 613.1d", "CR 613.1e")
    capability_dependencies: tuple[str, ...] = (DREAD_SLAVER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or effect.get("dying_ref") or "")
        target_object_id = str(effect.get("target_object_id") or "")
        raw_turn = effect.get("turn_sequence")
        turn_sequence = (
            int(raw_turn)
            if isinstance(raw_turn, int) and not isinstance(raw_turn, bool)
            else _current_turn_sequence(host_or_query)
        )
        damaged_by_source = bool(effect.get("damaged_by_source", False))
        if not target_ref and not target_object_id:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="missing_dying_creature_ref"),
                continuation_effect=FrozenMap({}),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mandatory_reanimate_trigger"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                DreadSlaverIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    target_object_id=target_object_id,
                    turn_sequence=turn_sequence,
                    damaged_by_source=damaged_by_source,
                ),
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
        raise SemanticChoiceError(f"{DREAD_SLAVER_NAME} trigger does not accept a player choice")


P2_B6_50_CHOICE_HANDLERS = (
    WizardMentorChoiceHandler(),
    DreadSlaverChoiceHandler(),
)
