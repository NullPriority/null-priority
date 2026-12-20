"""Stage B semantic choice handlers for P2 ``p2-sb-35`` (``p2-b2-20``).

1. ``BillPottsCopyChoiceHandler`` — copies the targeted instant/sorcery spell or
   activated ability and lets the controller keep its original target(s) or choose
   new legal target(s) for the copy (CR 707.10, CR 115.7d; Scryfall 2023-10-13).
2. ``ClaraPreGameColorChoiceHandler`` — validates a pregame color selection in
   ``{W, U, B, R, G}`` for Clara Oswald (CR 113.6, CR 204.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.p2_b2_20_runtime import (
    BILL_POTTS_HANDLER_ID,
    BILL_POTTS_OP,
    BILL_POTTS_RUNTIME_DEPS,
    BILL_POTTS_SNAPSHOT_CONTEXT,
    BillPottsCopyIntent,
    CLARA_OSWALD_HANDLER_ID,
    CLARA_OSWALD_OP,
    CLARA_OSWALD_RUNTIME_DEPS,
    VALID_COLORS,
    legal_retarget_candidates_for_snapshot,
)
from .model import (
    AutoContinue,
    ReferenceSetChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class BillPottsCopyChoiceHandler:
    operation: str = BILL_POTTS_OP
    handler_id: str = BILL_POTTS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.7d", "603.2i", "707.10")
    capability_dependencies: tuple[str, ...] = BILL_POTTS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_20_version",
        "player",
        BILL_POTTS_SNAPSHOT_CONTEXT,
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("execute_bill_potts_copy_intent",)
    replay_fixture: str = "bill_potts"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_35",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        snapshot = effect.get(BILL_POTTS_SNAPSHOT_CONTEXT)
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(snapshot, Mapping)
        ):
            raise SemanticChoiceError("Bill Potts copy effect is malformed")
        orig_targets = [str(t) for t in (snapshot.get("targets") or ())]
        candidates = legal_retarget_candidates_for_snapshot(context.query, snapshot, player)
        alternative_candidates = tuple(ref for ref in candidates if ref not in orig_targets)
        if len(orig_targets) != 1 or not alternative_candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_legal_targets": candidates}),
                auto_continue=AutoContinue(
                    reason="No alternative legal targets; copy keeps original target(s).",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may choose a new target for the copy (leave empty to keep the original target).",
                choice=ReferenceSetChoice(
                    "new_targets",
                    candidates,
                    minimum=0,
                    maximum=1,
                    distinct=True,
                ),
                public_context=FrozenMap({
                    "source_stack": str(snapshot.get("stack_ref") or ""),
                    "original_targets": orig_targets,
                }),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_legal_targets": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        snapshot = effect.get(BILL_POTTS_SNAPSHOT_CONTEXT)
        legal_targets = effect.get("_legal_targets") or ()
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(snapshot, Mapping)
        ):
            raise SemanticChoiceError("Bill Potts continuation is malformed")
        selected_raw = response.get("new_targets", ())
        if not isinstance(selected_raw, (list, tuple)):
            raise SemanticChoiceError("new_targets must be a sequence of target refs")
        if len(selected_raw) > 1:
            raise SemanticChoiceError("Bill Potts single-target copy accepts at most one replacement target")
        legal_set = {str(ref) for ref in legal_targets}
        new_targets: list[str] = []
        for ref in selected_raw:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Replacement target ref must be a nonempty string")
            if ref not in legal_set:
                raise SemanticChoiceError(f"Illegal replacement target {ref!r} for Bill Potts copy")
            new_targets.append(ref)
        intent = BillPottsCopyIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            snapshot=FrozenMap(thaw_value(snapshot)),
            new_targets=tuple(new_targets),
            reason="Bill Potts copy trigger",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ClaraPreGameColorChoiceHandler:
    operation: str = CLARA_OSWALD_OP
    handler_id: str = CLARA_OSWALD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("113.6", "204.3", "903.4")
    capability_dependencies: tuple[str, ...] = CLARA_OSWALD_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = ("p2_b2_20_version", "player")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("clara_choose_pregame_color",)
    replay_fixture: str = "clara_oswald"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_35",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a color for Clara Oswald before the game begins.",
                choice=ScalarChoice("color", VALID_COLORS),
                public_context=FrozenMap({"source_stack": context.stack_ref}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, query
        color = response.get("color")
        if type(color) is not str or color not in VALID_COLORS:
            raise SemanticChoiceError(f"Color must be one of {VALID_COLORS}, got {color!r}")
        return SemanticChoiceCompletion()


__all__ = ["BillPottsCopyChoiceHandler", "ClaraPreGameColorChoiceHandler"]
