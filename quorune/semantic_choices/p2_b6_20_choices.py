"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-260``
(``p2-b6-20``).

1. ``NoWitnessesChoiceHandler`` — Auto-continues and emits
   ``NoWitnessesIntent`` (each player controlling the most creatures
   investigates, then all creatures are destroyed).
2. ``ProjektorInspectorChoiceHandler`` — Optional yes/no choice to draw a card;
   if yes, emits ``ProjektorInspectorDrawIntent`` and prepends
   ``p2_b6_20_projektor_inspector_discard`` so the player chooses a card from
   hand (including the newly drawn card) to discard only if a card was drawn.
3. ``ProjektorInspectorDiscardChoiceHandler`` — Selects one card from the
   controller's hand to discard when the paired draw succeeded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_20_runtime import (
    NO_WITNESSES_CAPABILITY,
    NO_WITNESSES_HANDLER_ID,
    NO_WITNESSES_NAME,
    NO_WITNESSES_OP,
    PROJEKTOR_INSPECTOR_CAPABILITY,
    PROJEKTOR_INSPECTOR_DISCARD_HANDLER_ID,
    PROJEKTOR_INSPECTOR_DISCARD_OP,
    PROJEKTOR_INSPECTOR_HANDLER_ID,
    PROJEKTOR_INSPECTOR_NAME,
    PROJEKTOR_INSPECTOR_OP,
    PROJEKTOR_OPTION_NO,
    PROJEKTOR_OPTION_YES,
    NoWitnessesIntent,
    ProjektorInspectorDeclineIntent,
    ProjektorInspectorDiscardIntent,
    ProjektorInspectorDrawIntent,
    _current_turn_sequence,
    consume_projektor_inspector_draw_result,
    legal_hand_card_refs,
    peek_projektor_inspector_draw_result,
    players_with_most_creatures,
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
        for key in (field_name, "value", "choice", "option"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1:
        val = response[0]
        if isinstance(val, str) and val:
            return val
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "card_ref",
            "selected_ref",
            "selected_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected a single non-empty ref for {field_name}"
    )


@dataclass(frozen=True)
class NoWitnessesChoiceHandler:
    handler_id: str = NO_WITNESSES_HANDLER_ID
    operation: str = NO_WITNESSES_OP
    capability: str = NO_WITNESSES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2",
        "CR 701.7",
        "CR 701.35",
    )
    capability_dependencies: tuple[str, ...] = (NO_WITNESSES_CAPABILITY,)

    def prepare(
        self, host: Any, actor: str, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        source_ref = str(effect.get("source_ref") or "")
        controller = str(effect.get("player") or actor)
        max_count, investigating = players_with_most_creatures(host)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="no_witnesses_no_choice",
                details=FrozenMap(
                    {
                        "source_ref": source_ref,
                        "controller": controller,
                        "max_creature_count": max_count,
                        "investigating_players": investigating,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": NO_WITNESSES_OP,
                    "p2_b6_20_version": 1,
                    "player": controller,
                    "source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        host: Any,
        actor: str,
        effect: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        del host, response
        source_ref = str(effect.get("source_ref") or "")
        controller = str(effect.get("player") or actor)
        return SemanticChoiceCompletion(
            intents=(
                NoWitnessesIntent(
                    source_ref=source_ref,
                    controller=controller,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class ProjektorInspectorChoiceHandler:
    handler_id: str = PROJEKTOR_INSPECTOR_HANDLER_ID
    operation: str = PROJEKTOR_INSPECTOR_OP
    capability: str = PROJEKTOR_INSPECTOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 603.12",
        "CR 701.8",
        "CR 701.9",
        "CR 708.8",
    )
    capability_dependencies: tuple[str, ...] = (PROJEKTOR_INSPECTOR_CAPABILITY,)

    def prepare(
        self, host: Any, actor: str, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        source_ref = str(effect.get("source_ref") or "")
        controller = str(effect.get("player") or actor)
        trigger_event = str(effect.get("trigger_event") or "")
        trigger_subject_ref = str(effect.get("trigger_subject_ref") or "")
        draw_token = str(
            effect.get("draw_token")
            or f"t{_current_turn_sequence(host)}:{trigger_event}:{trigger_subject_ref}"
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PROJEKTOR_INSPECTOR_NAME}: You may draw a card. "
                    "If you do, discard a card."
                ),
                choice=ScalarChoice(
                    field_name="draw_choice",
                    legal_values=(PROJEKTOR_OPTION_YES, PROJEKTOR_OPTION_NO),
                ),
                public_context=FrozenMap(
                    {
                        "source_ref": source_ref,
                        "controller": controller,
                        "trigger_event": trigger_event,
                        "trigger_subject_ref": trigger_subject_ref,
                        "draw_token": draw_token,
                    }
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": PROJEKTOR_INSPECTOR_OP,
                    "p2_b6_20_version": 1,
                    "player": controller,
                    "source_ref": source_ref,
                    "trigger_event": trigger_event,
                    "trigger_subject_ref": trigger_subject_ref,
                    "draw_token": draw_token,
                }
            ),
        )

    def complete(
        self,
        host: Any,
        actor: str,
        effect: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        source_ref = str(effect.get("source_ref") or "")
        controller = str(effect.get("player") or actor)
        trigger_event = str(effect.get("trigger_event") or "")
        trigger_subject_ref = str(effect.get("trigger_subject_ref") or "")
        draw_token = str(
            effect.get("draw_token")
            or f"t{_current_turn_sequence(host)}:{trigger_event}:{trigger_subject_ref}"
        )
        choice = _extract_scalar(response, "draw_choice")
        if choice not in (PROJEKTOR_OPTION_YES, PROJEKTOR_OPTION_NO):
            raise SemanticChoiceError(
                f"Invalid draw_choice for {PROJEKTOR_INSPECTOR_NAME}: {choice!r}"
            )
        if choice == PROJEKTOR_OPTION_NO:
            return SemanticChoiceCompletion(
                intents=(
                    ProjektorInspectorDeclineIntent(
                        source_ref=source_ref,
                        controller=controller,
                        trigger_event=trigger_event,
                        trigger_subject_ref=trigger_subject_ref,
                    ),
                ),
                prepend_effects=(),
            )
        return SemanticChoiceCompletion(
            intents=(
                ProjektorInspectorDrawIntent(
                    source_ref=source_ref,
                    controller=controller,
                    draw_token=draw_token,
                    trigger_event=trigger_event,
                    trigger_subject_ref=trigger_subject_ref,
                ),
            ),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": PROJEKTOR_INSPECTOR_DISCARD_OP,
                        "p2_b6_20_version": 1,
                        "player": controller,
                        "source_ref": source_ref,
                        "draw_token": draw_token,
                        "trigger_event": trigger_event,
                        "trigger_subject_ref": trigger_subject_ref,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class ProjektorInspectorDiscardChoiceHandler:
    handler_id: str = PROJEKTOR_INSPECTOR_DISCARD_HANDLER_ID
    operation: str = PROJEKTOR_INSPECTOR_DISCARD_OP
    capability: str = PROJEKTOR_INSPECTOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.12",
        "CR 701.9",
    )
    capability_dependencies: tuple[str, ...] = (PROJEKTOR_INSPECTOR_CAPABILITY,)

    def prepare(
        self, host: Any, actor: str, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        source_ref = str(effect.get("source_ref") or "")
        controller = str(effect.get("player") or actor)
        trigger_event = str(effect.get("trigger_event") or "")
        trigger_subject_ref = str(effect.get("trigger_subject_ref") or "")
        draw_token = str(effect.get("draw_token") or "")

        drew = peek_projektor_inspector_draw_result(
            host, controller, source_ref, draw_token
        )
        if not drew:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="projektor_inspector_did_not_draw",
                    details=FrozenMap(
                        {
                            "source_ref": source_ref,
                            "controller": controller,
                            "draw_token": draw_token,
                        }
                    ),
                ),
                continuation_effect=FrozenMap({}),
            )

        hand_refs = legal_hand_card_refs(host, controller)
        if not hand_refs:
            consume_projektor_inspector_draw_result(
                host, controller, source_ref, draw_token
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="projektor_inspector_empty_hand",
                    details=FrozenMap(
                        {
                            "source_ref": source_ref,
                            "controller": controller,
                            "draw_token": draw_token,
                        }
                    ),
                ),
                continuation_effect=FrozenMap({}),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{PROJEKTOR_INSPECTOR_NAME}: Choose a card from your hand to discard.",
                choice=ObjectChoice(
                    field_name="discard_card_ref",
                    zones=("hand",),
                    minimum=1,
                    maximum=min(1, len(hand_refs)),
                    legal_refs=hand_refs,
                ),
                public_context=FrozenMap(
                    {
                        "source_ref": source_ref,
                        "controller": controller,
                        "draw_token": draw_token,
                        "trigger_event": trigger_event,
                        "trigger_subject_ref": trigger_subject_ref,
                    }
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": PROJEKTOR_INSPECTOR_DISCARD_OP,
                    "p2_b6_20_version": 1,
                    "player": controller,
                    "source_ref": source_ref,
                    "draw_token": draw_token,
                    "trigger_event": trigger_event,
                    "trigger_subject_ref": trigger_subject_ref,
                }
            ),
        )

    def complete(
        self,
        host: Any,
        actor: str,
        effect: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        source_ref = str(effect.get("source_ref") or "")
        controller = str(effect.get("player") or actor)
        trigger_event = str(effect.get("trigger_event") or "")
        trigger_subject_ref = str(effect.get("trigger_subject_ref") or "")
        draw_token = str(effect.get("draw_token") or "")

        selected_ref = _extract_single_ref(response, "discard_card_ref")
        legal_refs = legal_hand_card_refs(host, controller)
        if selected_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard_card_ref for {PROJEKTOR_INSPECTOR_NAME}: {selected_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ProjektorInspectorDiscardIntent(
                    source_ref=source_ref,
                    controller=controller,
                    discard_card_ref=selected_ref,
                    draw_token=draw_token,
                    trigger_event=trigger_event,
                    trigger_subject_ref=trigger_subject_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_20_CHOICE_HANDLERS: tuple[Any, ...] = (
    NoWitnessesChoiceHandler(),
    ProjektorInspectorChoiceHandler(),
    ProjektorInspectorDiscardChoiceHandler(),
)
