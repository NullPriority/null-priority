"""Consolidated P2 Stage B choices module: tokens_counters_15_choices.

Bundles: p2_b3_22_choices, p2_b3_44_choices
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_mirror_rashmi_runtime import (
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
from ..semantic_runtime.tokens_counters_17_runtime import (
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


# === p2_b3_22_choices ===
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


# === p2_b3_44_choices ===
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
