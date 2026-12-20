"""Stage B semantic choice handlers for P2 Batch ``p2-b3-44`` (``p2-sb-104``).

1. ``DeclarationInStoneTargetChoiceHandler`` — when Declaration in Stone is cast
   without a pre-bound target, prompts the controller to choose a target
   creature on the battlefield.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_44_runtime import (
    DECLARATION_IN_STONE_DEPS,
    DECLARATION_IN_STONE_NAME,
    DECLARATION_IN_STONE_OP,
    DECLARATION_IN_STONE_TARGET_HANDLER_ID,
    DeclarationInStoneResolveIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class DeclarationInStoneTargetChoiceHandler:
    requires_round_responder: bool = False
    operation: str = DECLARATION_IN_STONE_OP
    handler_id: str = DECLARATION_IN_STONE_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("201.2a", "701.10", "701.35")
    capability_dependencies: tuple[str, ...] = DECLARATION_IN_STONE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_44_version",
        "controller",
        "player",
        "stack_ref",
        "target_object_id",
        "target_ref",
        "eligible_refs",
        "eligible_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DeclarationInStoneResolveIntent",)
    replay_fixture: str = "declaration-in-stone-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_104",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the spell controller may resolve Declaration in Stone")

        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))

        cont = FrozenMap({
            "p2_b3_44_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": tuple(str(o) for o in (effect.get("eligible_object_ids") or ())),
        })

        if target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{DECLARATION_IN_STONE_NAME} target is already bound."),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No eligible creature targets on the battlefield for {DECLARATION_IN_STONE_NAME}."),
            )

        request = SemanticChoiceRequest(
            prompt="Choose a target creature for Declaration in Stone.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="any",
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=cont)

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or context.stack_controller)
        stack_ref = str(continuation_effect.get("stack_ref") or context.stack_ref)
        target_object_id = continuation_effect.get("target_object_id")
        target_ref = continuation_effect.get("target_ref")

        if not target_object_id and not target_ref:
            eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
            eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))
            if eligible_refs:
                raw_choice = response.get("target_ref")
                if isinstance(raw_choice, (list, tuple)):
                    chosen = str(raw_choice[0]) if raw_choice else ""
                else:
                    chosen = str(raw_choice or "")
                if chosen not in eligible_refs:
                    raise SemanticChoiceError(f"Illegal Declaration in Stone target: {chosen!r}")
                target_ref = chosen
                idx = eligible_refs.index(chosen)
                if idx < len(eligible_oids):
                    target_object_id = eligible_oids[idx]

        intent = DeclarationInStoneResolveIntent(
            actor=controller,
            stack_ref=stack_ref,
            target_object_id=target_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_44_CHOICE_HANDLERS: tuple[Any, ...] = (
    DeclarationInStoneTargetChoiceHandler(),
)

__all__ = [
    "DeclarationInStoneTargetChoiceHandler",
    "P2_B3_44_CHOICE_HANDLERS",
]
