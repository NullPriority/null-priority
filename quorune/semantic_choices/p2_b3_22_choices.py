"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-22`` (``p2-sb-82``).

1. ``RashmiAndRagavanChoiceHandler`` — optional choice allowing the controller
   to cast the exiled card without paying its mana cost when it is a non-land
   spell with mana value less than the number of artifacts they control. If
   declined ("If you don't cast it this way"), grants cast-from-exile
   permission for the rest of this turn.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_22_runtime import (
    RASHMI_AND_RAGAVAN_CHOICE_HANDLER_ID,
    RASHMI_AND_RAGAVAN_DEPS,
    RASHMI_AND_RAGAVAN_NAME,
    RASHMI_AND_RAGAVAN_OP,
    RashmiAndRagavanFreeCastIntent,
    RashmiAndRagavanGrantPermissionIntent,
    RashmiAndRagavanNoopIntent,
)
from .model import (
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Any) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("objects") or response.get("selected_refs") or ()
    else:
        raw = getattr(response, "selected_refs", ()) or ()
    return tuple(str(r) for r in raw if r)


@dataclass(frozen=True, slots=True)
class RashmiAndRagavanChoiceHandler:
    requires_round_responder: bool = False
    operation: str = RASHMI_AND_RAGAVAN_OP
    handler_id: str = RASHMI_AND_RAGAVAN_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("601.2", "603.2", "608.2g", "701.10")
    capability_dependencies: tuple[str, ...] = RASHMI_AND_RAGAVAN_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_22_version",
        "controller",
        "stack_ref",
        "exiled_card_ref",
    )
    private_data: tuple[str, ...] = ("exiled_card_ref",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "RashmiAndRagavanFreeCastIntent",
        "RashmiAndRagavanGrantPermissionIntent",
        "RashmiAndRagavanNoopIntent",
    )
    replay_fixture: str = "rashmi-and-ragavan-first-spell-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_82",)

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        exiled_ref = str(effect.get("exiled_card_ref") or "").strip()
        if not exiled_ref:
            raise SemanticChoiceError(f"{RASHMI_AND_RAGAVAN_NAME} requires an exiled_card_ref")
        if context.actor != controller:
            raise SemanticChoiceError(f"Only {RASHMI_AND_RAGAVAN_NAME}'s controller may make this choice")

        continuation = FrozenMap({
            "op": self.operation,
            "p2_b3_22_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "exiled_card_ref": exiled_ref,
        })
        request = SemanticChoiceRequest(
            prompt=(
                f"{RASHMI_AND_RAGAVAN_NAME}: cast {exiled_ref} without paying its mana cost? "
                "(Choose it to cast free, or choose nothing to be able to cast it this turn.)"
            ),
            choice=ObjectChoice(
                field_name="objects",
                legal_refs=(exiled_ref,),
                zones=("exile",),
                visibility="actor_private",
                minimum=0,
                maximum=1,
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=continuation)

    def complete(self, effect: Mapping[str, Any], response: Any, context: Any) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        exiled_ref = str(effect.get("exiled_card_ref") or "").strip()
        if not exiled_ref:
            return SemanticChoiceCompletion(
                intents=(
                    RashmiAndRagavanNoopIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        reason=RASHMI_AND_RAGAVAN_NAME,
                    ),
                )
            )
        selected = _extract_selected_refs(response)
        if any(r != exiled_ref for r in selected):
            raise SemanticChoiceError(f"Illegal selection for {RASHMI_AND_RAGAVAN_NAME}: {selected!r}")
        if exiled_ref in selected:
            return SemanticChoiceCompletion(
                intents=(
                    RashmiAndRagavanFreeCastIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        exiled_card_ref=exiled_ref,
                        reason=RASHMI_AND_RAGAVAN_NAME,
                    ),
                )
            )
        return SemanticChoiceCompletion(
            intents=(
                RashmiAndRagavanGrantPermissionIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    exiled_card_ref=exiled_ref,
                    reason=RASHMI_AND_RAGAVAN_NAME,
                ),
            )
        )


P2_B3_22_CHOICE_HANDLERS: tuple[Any, ...] = (RashmiAndRagavanChoiceHandler(),)
