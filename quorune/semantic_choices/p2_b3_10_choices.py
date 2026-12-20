"""Stage B semantic choice handlers for P2 ``p2-sb-70`` (``p2-b3-10``).

Implements ``RepeatedReverberationCopyChoiceHandler``:
- When the resolving Repeated Reverberation delayed trigger fires on an instant
  spell, sorcery spell, or loyalty ability:
  - Copies it ``copy_count`` (2) times on the stack.
  - For each copy, if the original has a single target and legal retarget candidates
    exist, lets the controller optionally choose a new target (or keep the original).
  - If there are no targets or no alternative candidates, auto-continues directly
    to ``RepeatedReverberationCopyIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import thaw_value
from ..semantic_runtime.p2_b3_10_runtime import (
    REPEATED_REVERBERATION_COPY_COUNT,
    REPEATED_REVERBERATION_COPY_HANDLER_ID,
    REPEATED_REVERBERATION_COPY_OP,
    REPEATED_REVERBERATION_NAME,
    REPEATED_REVERBERATION_RUNTIME_DEPS,
    RepeatedReverberationCopyIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _unpack_state(
    effect: Mapping[str, Any],
) -> tuple[str, str, int, dict[str, Any], tuple[str, ...], tuple[tuple[str, ...], ...]]:
    if effect.get("p2_b3_10_version") != 1:
        raise SemanticChoiceError("Repeated Reverberation copy effect version is invalid")
    actor = effect.get("_actor")
    stack_ref = effect.get("_stack_ref")
    copy_count = effect.get("_copy_count", REPEATED_REVERBERATION_COPY_COUNT)
    raw_snap = effect.get("_snapshot")
    if (
        type(actor) is not str
        or not actor
        or type(stack_ref) is not str
        or not stack_ref
        or type(copy_count) is not int
        or copy_count < 1
        or not isinstance(raw_snap, Mapping)
    ):
        raise SemanticChoiceError("Repeated Reverberation copy effect is malformed")
    snap = thaw_value(raw_snap)
    legal = tuple(str(x) for x in (effect.get("_legal_retargets") or ()))
    raw_chosen = effect.get("_chosen_retargets") or ()
    chosen: list[tuple[str, ...]] = []
    for entry in raw_chosen:
        if isinstance(entry, (list, tuple)):
            chosen.append(tuple(str(x) for x in entry))
        else:
            raise SemanticChoiceError("Repeated Reverberation chosen retarget entry is malformed")
    return actor, stack_ref, copy_count, snap, legal, tuple(chosen)


@dataclass(frozen=True, slots=True)
class RepeatedReverberationCopyChoiceHandler:
    operation: str = REPEATED_REVERBERATION_COPY_OP
    handler_id: str = REPEATED_REVERBERATION_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    event: str = "resolve"
    rule_references: tuple[str, ...] = ("115.7d", "603.7", "606", "707.10")
    capability_dependencies: tuple[str, ...] = REPEATED_REVERBERATION_RUNTIME_DEPS
    requires_round_responder: bool = False

    def prepare(
        self,
        effect: Mapping[str, Any],
        query: Any,
        context: Any,
    ) -> SemanticChoicePreparation:
        del query, context
        actor, stack_ref, copy_count, snap, legal, chosen = _unpack_state(effect)
        orig_targets = tuple(str(t) for t in (snap.get("targets") or ()))
        if len(orig_targets) != 1 or not legal or len(chosen) >= copy_count:
            return AutoContinue()
        copy_index = len(chosen) + 1
        orig_target = orig_targets[0]
        options = [orig_target] + [cand for cand in legal if cand != orig_target]
        return SemanticChoiceRequest(
            actor=actor,
            prompt=(
                f"{REPEATED_REVERBERATION_NAME}: choose target for copy "
                f"{copy_index} of {copy_count} (default: {orig_target})."
            ),
            choices=(
                ScalarChoice(
                    field="target",
                    label=f"Copy {copy_index} target",
                    options=tuple(options),
                    default=orig_target,
                ),
            ),
            public_context={
                "card_name": REPEATED_REVERBERATION_NAME,
                "stack_ref": stack_ref,
                "copy_index": copy_index,
                "copy_count": copy_count,
                "original_target": orig_target,
            },
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Mapping[str, Any] | None,
        query: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        del query, context
        actor, stack_ref, copy_count, snap, legal, chosen = _unpack_state(effect)
        orig_targets = tuple(str(t) for t in (snap.get("targets") or ()))

        if len(orig_targets) != 1 or not legal or len(chosen) >= copy_count:
            return SemanticChoiceCompletion(
                intents=(
                    RepeatedReverberationCopyIntent(
                        actor=actor,
                        stack_ref=stack_ref,
                        snapshot=effect["_snapshot"],
                        copy_count=copy_count,
                        new_targets_list=chosen,
                    ),
                ),
            )

        orig_target = orig_targets[0]
        allowed = {orig_target, *legal}
        raw_choice = (response or {}).get("target", orig_target)
        chosen_target = str(raw_choice) if raw_choice is not None else orig_target
        if chosen_target not in allowed:
            raise SemanticChoiceError(
                f"Illegal target {chosen_target!r} selected for {REPEATED_REVERBERATION_NAME} copy"
            )
        updated = (*chosen, (chosen_target,))
        if len(updated) >= copy_count:
            return SemanticChoiceCompletion(
                intents=(
                    RepeatedReverberationCopyIntent(
                        actor=actor,
                        stack_ref=stack_ref,
                        snapshot=effect["_snapshot"],
                        copy_count=copy_count,
                        new_targets_list=updated,
                    ),
                ),
            )
        next_effect = dict(effect)
        next_effect["_chosen_retargets"] = [list(entry) for entry in updated]
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


P2_B3_10_CHOICE_HANDLERS: tuple[Any, ...] = (
    RepeatedReverberationCopyChoiceHandler(),
)

__all__ = [
    "P2_B3_10_CHOICE_HANDLERS",
    "RepeatedReverberationCopyChoiceHandler",
]
