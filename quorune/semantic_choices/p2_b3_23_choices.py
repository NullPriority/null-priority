"""Stage B semantic choice handlers for P2 Batch ``p2-b3-23`` (``p2-sb-83``).

1. ``RiseAndShineTargetChoiceHandler`` — when Rise and Shine is cast normally
   (not overloaded) without a pre-bound target, prompts the controller to choose
   a noncreature artifact they control. When overloaded, auto-continues with no
   target (CR 702.96a).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_23_runtime import (
    RISE_AND_SHINE_DEPS,
    RISE_AND_SHINE_NAME,
    RISE_AND_SHINE_RESOLVE_OP,
    RISE_AND_SHINE_TARGET_HANDLER_ID,
    RiseAndShineResolveIntent,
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
class RiseAndShineTargetChoiceHandler:
    requires_round_responder: bool = False
    operation: str = RISE_AND_SHINE_RESOLVE_OP
    handler_id: str = RISE_AND_SHINE_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1a", "613.1d", "613.4b", "702.96a")
    capability_dependencies: tuple[str, ...] = RISE_AND_SHINE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_23_version",
        "controller",
        "player",
        "stack_ref",
        "overloaded",
        "target_object_id",
        "target_ref",
        "eligible_refs",
        "eligible_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("RiseAndShineResolveIntent",)
    replay_fixture: str = "rise-and-shine-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_83",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the spell controller may resolve Rise and Shine")

        overloaded = bool(effect.get("overloaded"))
        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))

        cont = FrozenMap({
            "p2_b3_23_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "overloaded": overloaded,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": tuple(str(o) for o in (effect.get("eligible_object_ids") or ())),
        })

        if overloaded:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{RISE_AND_SHINE_NAME} was overloaded; affects each noncreature artifact you control."),
            )

        if target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{RISE_AND_SHINE_NAME} target is already bound."),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No eligible noncreature artifacts controlled by {controller}."),
            )

        request = SemanticChoiceRequest(
            actor=controller,
            prompt="Choose a target noncreature artifact you control for Rise and Shine.",
            fields=(
                ObjectChoice(
                    field="target_ref",
                    legal_refs=eligible_refs,
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
            ),
            summary="Rise and Shine target selection",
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
        overloaded = bool(continuation_effect.get("overloaded"))
        target_object_id = continuation_effect.get("target_object_id")
        target_ref = continuation_effect.get("target_ref")

        if not overloaded and not target_object_id and not target_ref:
            eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
            eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))
            if eligible_refs:
                raw_choice = response.get("target_ref")
                if isinstance(raw_choice, (list, tuple)):
                    chosen = str(raw_choice[0]) if raw_choice else ""
                else:
                    chosen = str(raw_choice or "")
                if chosen not in eligible_refs:
                    raise SemanticChoiceError(f"Illegal Rise and Shine target: {chosen!r}")
                target_ref = chosen
                idx = eligible_refs.index(chosen)
                if idx < len(eligible_oids):
                    target_object_id = eligible_oids[idx]

        intent = RiseAndShineResolveIntent(
            actor=controller,
            stack_ref=stack_ref,
            overloaded=overloaded,
            target_object_id=target_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_23_CHOICE_HANDLERS: tuple[Any, ...] = (
    RiseAndShineTargetChoiceHandler(),
)

__all__ = [
    "P2_B3_23_CHOICE_HANDLERS",
    "RiseAndShineTargetChoiceHandler",
]
