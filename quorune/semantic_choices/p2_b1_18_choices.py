"""Stage B semantic choice handler for Boltbender (``p2-sb-09`` / ``p2-b1-18``).

"When this creature is turned face up, you may choose new targets for any number
of other spells and/or abilities."

Phase 1 lets the controller choose 0..N other targeted spells/abilities on the
stack via ``ReferenceSetChoice``. Phase 2 delegates each selected stack item to
the canonical ``StackTargetChoiceHandler`` (``retarget_stack_item`` with
``optional_stack_target_change=1``), enforcing CR 115.5, CR 115.7d legality
from the target item's controller's perspective, unchanged target counts,
unchanged damage/counter divisions, and ward trigger announcements.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b1_18_runtime import (
    BOLTBENDER_HANDLER_ID,
    BOLTBENDER_OP,
    BOLTBENDER_RUNTIME_DEPS,
)
from ..stack_target_change_model import (
    OPTIONAL_STACK_TARGET_CHANGE_FIELD,
    REPRESENTED_STACK_TARGET_CHANGE_KINDS,
)
from .model import (
    AutoContinue,
    ReferenceSetChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_other_targeted_stack_refs(query: Any, exclude_ref: str) -> tuple[str, ...]:
    refs = [
        row.ref
        for row in query.stack_rows
        if row.ref != exclude_ref
        and row.kind in REPRESENTED_STACK_TARGET_CHANGE_KINDS
        and bool(row.targets)
    ]
    return tuple(sorted(set(refs)))


@dataclass(frozen=True, slots=True)
class BoltbenderRetargetChoiceHandler:
    operation: str = BOLTBENDER_OP
    handler_id: str = BOLTBENDER_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.5", "115.7", "603.2", "702.168", "708.8")
    capability_dependencies: tuple[str, ...] = BOLTBENDER_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_18_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("retarget_stack_item (optional_stack_target_change=1)",)
    replay_fixture: str = "boltbender"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_09",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Boltbender retarget effect is malformed")
        candidates = _eligible_other_targeted_stack_refs(context.query, context.stack_ref)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other targeted spells or abilities on the stack.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may choose new targets for any number of other spells and/or abilities.",
                choice=ReferenceSetChoice(
                    "stack_refs",
                    candidates,
                    minimum=0,
                    maximum=len(candidates),
                    distinct=True,
                ),
                public_context=FrozenMap({"source_stack": context.stack_ref}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, (tuple, list))
        ):
            raise SemanticChoiceError("Boltbender continuation is invalid")
        candidate_set = {str(ref) for ref in candidates}
        selected = response.get("stack_refs", ())
        if not isinstance(selected, (list, tuple)):
            raise SemanticChoiceError("Selected stack items must be a sequence of stack refs")
        seen: set[str] = set()
        retarget_effects: list[FrozenMap] = []
        for ref in selected:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Every selected stack item must be a nonempty ref string")
            if ref == continuation.stack_ref:
                raise SemanticChoiceError("Boltbender cannot choose its own resolving ability")
            if ref in seen:
                raise SemanticChoiceError(f"Duplicate stack item {ref!r}")
            seen.add(ref)
            if ref not in candidate_set:
                raise SemanticChoiceError(f"Stack item {ref!r} is not an eligible targeted spell or ability")
            row = query.stack_object(ref, exclude_ref=continuation.stack_ref)
            if row is None or not row.targets:
                continue
            retarget_effects.append(
                FrozenMap({
                    "op": "retarget_stack_item",
                    "stack": ref,
                    OPTIONAL_STACK_TARGET_CHANGE_FIELD: 1,
                })
            )
        if not retarget_effects:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(prepend_effects=tuple(retarget_effects))


__all__ = ["BoltbenderRetargetChoiceHandler"]
