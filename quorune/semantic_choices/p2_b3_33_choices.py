"""Stage B semantic choice handlers for P2 Batch ``p2-b3-33`` (``p2-sb-93``).

1. ``CryptekTargetChoiceHandler`` — prompts the controller to choose another target
   artifact creature they control (public battlefield choice, min=1, max=1) when no
   target is pre-bound.
2. ``EpistolaryLibrarianCastChoiceHandler`` — prompts the controller (actor-private
   hand choice, min=0, max=1) to optionally cast a nonland spell with mana value X
   or less from their hand without paying its mana cost, where X is the number of
   attacking creatures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_33_runtime import (
    CRYPTEK_ACTIVATE_OP,
    CRYPTEK_DEPS,
    CRYPTEK_NAME,
    CRYPTEK_TARGET_HANDLER_ID,
    CryptekRegisterDelayedReturnIntent,
    EPISTOLARY_LIBRARIAN_ATTACK_OP,
    EPISTOLARY_LIBRARIAN_CHOICE_HANDLER_ID,
    EPISTOLARY_LIBRARIAN_DEPS,
    EPISTOLARY_LIBRARIAN_NAME,
    EpistolaryLibrarianFreeCastIntent,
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
class CryptekTargetChoiceHandler:
    requires_round_responder: bool = False
    operation: str = CRYPTEK_ACTIVATE_OP
    handler_id: str = CRYPTEK_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602.2", "603.7", "700.4")
    capability_dependencies: tuple[str, ...] = CRYPTEK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_33_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "target_object_id",
        "target_ref",
        "eligible_refs",
        "eligible_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("CryptekRegisterDelayedReturnIntent",)
    replay_fixture: str = "cryptek-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_93",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only the ability controller may resolve {CRYPTEK_NAME}")

        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_object_ids = tuple(str(o) for o in (effect.get("eligible_object_ids") or ()))

        cont = FrozenMap({
            "p2_b3_33_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": eligible_object_ids,
        })

        if target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{CRYPTEK_NAME} target is already bound."),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No eligible artifact creatures controlled by {controller}."),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose another target artifact creature you control for {CRYPTEK_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="controller",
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
        eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
        eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))

        selected_ref = response.get("target_ref")
        if isinstance(selected_ref, (list, tuple)):
            selected_ref = selected_ref[0] if selected_ref else None
        if selected_ref is None:
            selected_ref = continuation_effect.get("target_ref")

        target_object_id = continuation_effect.get("target_object_id")
        if selected_ref is not None:
            selected_ref = str(selected_ref)
            if eligible_refs and selected_ref not in eligible_refs and not continuation_effect.get("target_ref"):
                raise SemanticChoiceError(f"Selected target {selected_ref!r} is not legal for {CRYPTEK_NAME}")
            if selected_ref in eligible_refs:
                idx = eligible_refs.index(selected_ref)
                if idx < len(eligible_oids):
                    target_object_id = eligible_oids[idx]

        if not selected_ref and not target_object_id:
            return SemanticChoiceCompletion(intents=(), events=())

        intent = CryptekRegisterDelayedReturnIntent(
            actor=controller,
            stack_ref=stack_ref,
            target_object_id=str(target_object_id or selected_ref),
            target_ref=str(selected_ref or target_object_id),
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
        )
        return SemanticChoiceCompletion(intents=(intent,), events=())


@dataclass(frozen=True, slots=True)
class EpistolaryLibrarianCastChoiceHandler:
    requires_round_responder: bool = False
    operation: str = EPISTOLARY_LIBRARIAN_ATTACK_OP
    handler_id: str = EPISTOLARY_LIBRARIAN_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "508.1", "603.2", "608.2g")
    capability_dependencies: tuple[str, ...] = EPISTOLARY_LIBRARIAN_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_33_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "attacking_count",
        "eligible_refs",
        "eligible_logical_ids",
        "eligible_names",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("EpistolaryLibrarianFreeCastIntent",)
    replay_fixture: str = "epistolary-librarian-free-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_93",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only the ability controller may resolve {EPISTOLARY_LIBRARIAN_NAME}")

        attacking_count = int(effect.get("attacking_count") or 0)
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_logical_ids = tuple(str(x) for x in (effect.get("eligible_logical_ids") or ()))
        eligible_names = tuple(str(x) for x in (effect.get("eligible_names") or ()))

        cont = FrozenMap({
            "p2_b3_33_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "attacking_count": attacking_count,
            "eligible_refs": eligible_refs,
            "eligible_logical_ids": eligible_logical_ids,
            "eligible_names": eligible_names,
        })

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"No eligible spells in hand with mana value {attacking_count} or less."
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may cast a spell with mana value {attacking_count} or less "
                f"from your hand without paying its mana cost ({EPISTOLARY_LIBRARIAN_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=eligible_refs,
                zones=("hand",),
                minimum=0,
                maximum=1,
                visibility="actor_private",
                controller_relation="controller",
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
        attacking_count = int(continuation_effect.get("attacking_count") or 0)
        eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
        eligible_logical_ids = tuple(str(x) for x in (continuation_effect.get("eligible_logical_ids") or ()))

        selected = response.get("card_ref")
        if isinstance(selected, (list, tuple)):
            selected = selected[0] if selected else None

        if selected is None or str(selected) == "":
            intent = EpistolaryLibrarianFreeCastIntent(
                actor=controller,
                stack_ref=stack_ref,
                card_ref=None,
                expected_logical_object_id=None,
                attacking_count=attacking_count,
                source_object_id=continuation_effect.get("source_object_id"),
                source_ref=continuation_effect.get("source_ref"),
            )
            return SemanticChoiceCompletion(intents=(intent,), events=())

        card_ref = str(selected)
        if card_ref not in eligible_refs:
            raise SemanticChoiceError(
                f"Selected card {card_ref!r} is not eligible for {EPISTOLARY_LIBRARIAN_NAME}"
            )
        idx = eligible_refs.index(card_ref)
        expected_logical = eligible_logical_ids[idx] if idx < len(eligible_logical_ids) else None

        intent = EpistolaryLibrarianFreeCastIntent(
            actor=controller,
            stack_ref=stack_ref,
            card_ref=card_ref,
            expected_logical_object_id=expected_logical or None,
            attacking_count=attacking_count,
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
        )
        return SemanticChoiceCompletion(intents=(intent,), events=())


P2_B3_33_CHOICE_HANDLERS: tuple[Any, ...] = (
    CryptekTargetChoiceHandler(),
    EpistolaryLibrarianCastChoiceHandler(),
)

__all__ = [
    "CryptekTargetChoiceHandler",
    "EpistolaryLibrarianCastChoiceHandler",
    "P2_B3_33_CHOICE_HANDLERS",
]
