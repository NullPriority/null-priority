"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-268``
(``p2-b6-28``).

1. ``GlorfindelDauntlessRescuerChoiceHandler`` — Chooses one blocking mode
   (``must_be_blocked`` or ``cant_be_blocked_by_more_than_one``) and emits
   ``GlorfindelDauntlessRescuerIntent`` to grant +1/+1 until end of turn.
2. ``GorbagOfMinasMorgulChoiceHandler`` — Offers to sacrifice the Goblin or
   Orc that dealt combat damage to a player.
3. ``GorbagModeChoiceHandler`` — Chooses between drawing a card or creating a
   Treasure token and emits ``GorbagOfMinasMorgulIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_28_runtime import (
    GLORFINDEL_CAPABILITY,
    GLORFINDEL_HANDLER_ID,
    GLORFINDEL_MODES,
    GLORFINDEL_NAME,
    GLORFINDEL_OP,
    GORBAG_CAPABILITY,
    GORBAG_HANDLER_ID,
    GORBAG_MODE_HANDLER_ID,
    GORBAG_MODE_OP,
    GORBAG_MODES,
    GORBAG_NAME,
    GORBAG_OP,
    GORBAG_OPTION_DECLINE,
    GORBAG_OPTION_SACRIFICE,
    GORBAG_SACRIFICE_OPTIONS,
    GlorfindelDauntlessRescuerIntent,
    GorbagOfMinasMorgulIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    _is_goblin_or_orc,
    _resolve_trigger_subject,
)
from .model import (
    AutoContinue,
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
        for key in (field_name, "value", "choice", "option", "mode", "action"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


@dataclass(frozen=True)
class GlorfindelDauntlessRescuerChoiceHandler:
    handler_id: str = GLORFINDEL_HANDLER_ID
    operation: str = GLORFINDEL_OP
    capability: str = GLORFINDEL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 509.1b",
        "CR 509.1c",
        "CR 603.2",
        "CR 613.4c",
        "CR 700.2",
        "CR 701.18",
    )
    capability_dependencies: tuple[str, ...] = (GLORFINDEL_CAPABILITY,)

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(effect.get("source_ref") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", ""))
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host))

        if not source_ref and getattr(item, "source_object_id", None):
            source_card = _card_by_object_id_or_ref(host, str(item.source_object_id))
            if source_card is not None:
                source_ref = str(getattr(source_card, "ref", ""))

        continuation = FrozenMap(
            {
                "op": GLORFINDEL_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": instruction_pointer,
            }
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GLORFINDEL_NAME}: Choose one — Glorfindel must be blocked this turn "
                f"if able, or can't be blocked by more than one creature each combat this turn. "
                f"(Glorfindel gets +1/+1 until end of turn.)"
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=GLORFINDEL_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GLORFINDEL_NAME,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "turn_sequence": turn_seq,
                    "modes": GLORFINDEL_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        mode = _extract_scalar(response, "mode")
        if mode not in GLORFINDEL_MODES:
            raise SemanticChoiceError(
                f"Invalid mode {mode!r} for {GLORFINDEL_NAME}; expected one of {GLORFINDEL_MODES}"
            )
        actor = str(continuation_effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(continuation_effect.get("source_ref") or "")
        stack_ref = str(continuation_effect.get("stack_ref") or getattr(item, "ref", ""))
        turn_seq = int(continuation_effect.get("turn_sequence") or _current_turn_sequence(host))
        ip = int(continuation_effect.get("instruction_pointer") or 0)

        intent = GlorfindelDauntlessRescuerIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            mode=mode,
            turn_sequence=turn_seq,
            instruction_pointer=ip,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class GorbagOfMinasMorgulChoiceHandler:
    handler_id: str = GORBAG_HANDLER_ID
    operation: str = GORBAG_OP
    capability: str = GORBAG_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 603.12",
        "CR 701.17",
    )
    capability_dependencies: tuple[str, ...] = (GORBAG_CAPABILITY,)

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(effect.get("source_ref") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", ""))
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host))

        subject = _resolve_trigger_subject(host, item, effect)
        subject_ref = str(getattr(subject, "ref", "")) if subject is not None else str(effect.get("subject_ref") or "")

        eligible = (
            subject is not None
            and getattr(subject, "zone", None) == "battlefield"
            and getattr(subject, "controller", None) == actor
            and _is_goblin_or_orc(host, subject)
        )
        if not eligible:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_eligible_goblin_or_orc_to_sacrifice"),
                continuation_effect=FrozenMap({}),
            )

        subject_name = str(getattr(subject, "printed_name", subject_ref))
        continuation = FrozenMap(
            {
                "op": GORBAG_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "subject_ref": subject_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": instruction_pointer,
            }
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GORBAG_NAME}: You may sacrifice {subject_name}. "
                f"When you do, choose to draw a card or create a Treasure token."
            ),
            choice=ScalarChoice(
                field_name="action",
                legal_values=GORBAG_SACRIFICE_OPTIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GORBAG_NAME,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "subject_ref": subject_ref,
                    "subject_name": subject_name,
                    "turn_sequence": turn_seq,
                    "options": GORBAG_SACRIFICE_OPTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        action = _extract_scalar(response, "action")
        if action not in GORBAG_SACRIFICE_OPTIONS:
            raise SemanticChoiceError(
                f"Invalid action {action!r} for {GORBAG_NAME}; expected one of {GORBAG_SACRIFICE_OPTIONS}"
            )
        actor = str(continuation_effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(continuation_effect.get("source_ref") or "")
        stack_ref = str(continuation_effect.get("stack_ref") or getattr(item, "ref", ""))
        subject_ref = str(continuation_effect.get("subject_ref") or "")
        turn_seq = int(continuation_effect.get("turn_sequence") or _current_turn_sequence(host))
        ip = int(continuation_effect.get("instruction_pointer") or 0)

        if action == GORBAG_OPTION_DECLINE:
            intent = GorbagOfMinasMorgulIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                subject_ref=subject_ref,
                action=GORBAG_OPTION_DECLINE,
                mode="",
                turn_sequence=turn_seq,
                instruction_pointer=ip,
            )
            return SemanticChoiceCompletion(
                intents=(intent,),
                prepend_effects=(),
            )

        mode_effect = FrozenMap(
            {
                "op": GORBAG_MODE_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "subject_ref": subject_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": ip,
            }
        )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(mode_effect,),
        )


@dataclass(frozen=True)
class GorbagModeChoiceHandler:
    handler_id: str = GORBAG_MODE_HANDLER_ID
    operation: str = GORBAG_MODE_OP
    capability: str = GORBAG_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.10a",
        "CR 603.12",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (GORBAG_CAPABILITY,)

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(effect.get("source_ref") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", ""))
        subject_ref = str(effect.get("subject_ref") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host))

        continuation = FrozenMap(
            {
                "op": GORBAG_MODE_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "subject_ref": subject_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": int(effect.get("instruction_pointer") or instruction_pointer),
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{GORBAG_NAME}: Choose one — Draw a card, or create a Treasure token.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=GORBAG_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GORBAG_NAME,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "subject_ref": subject_ref,
                    "turn_sequence": turn_seq,
                    "modes": GORBAG_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        mode = _extract_scalar(response, "mode")
        if mode not in GORBAG_MODES:
            raise SemanticChoiceError(
                f"Invalid mode {mode!r} for {GORBAG_NAME}; expected one of {GORBAG_MODES}"
            )
        actor = str(continuation_effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(continuation_effect.get("source_ref") or "")
        stack_ref = str(continuation_effect.get("stack_ref") or getattr(item, "ref", ""))
        subject_ref = str(continuation_effect.get("subject_ref") or "")
        turn_seq = int(continuation_effect.get("turn_sequence") or _current_turn_sequence(host))
        ip = int(continuation_effect.get("instruction_pointer") or 0)

        intent = GorbagOfMinasMorgulIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            subject_ref=subject_ref,
            action=GORBAG_OPTION_SACRIFICE,
            mode=mode,
            turn_sequence=turn_seq,
            instruction_pointer=ip,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B6_28_CHOICE_HANDLERS = (
    GlorfindelDauntlessRescuerChoiceHandler(),
    GorbagOfMinasMorgulChoiceHandler(),
    GorbagModeChoiceHandler(),
)
