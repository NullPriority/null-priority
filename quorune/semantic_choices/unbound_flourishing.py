"""Semantic choice handler for Unbound Flourishing optional retargeting of copied X spell/ability."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.unbound_flourishing import (
    CAPABILITY_COPY_X,
    COPY_X_HANDLER_ID,
    COPY_X_OPERATION,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .model import automatic_preparation


@dataclass(frozen=True, slots=True)
class UnboundFlourishingRetargetChoiceHandler:
    operation: str = COPY_X_OPERATION
    handler_id: str = COPY_X_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("707.10", "107.3", "603.2")
    capability_dependencies: tuple[str, ...] = (CAPABILITY_COPY_X,)
    continuation_fields: tuple[str, ...] = (
        "schema_version",
        "player",
        "copied_item_id",
        "copied_kind",
        "x_value",
        "existing_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "copied_item_id",
        "copied_kind",
        "x_value",
        "existing_targets",
    )
    mutation_path: tuple[str, ...] = ("stack",)
    replay_fixture: str = "unbound-flourishing-copy-x-retarget"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_ashling_unbound",)

    def prepare(self, effect, context):
        actor = effect.get("player") or context.actor
        copied_item_id = effect.get("copied_item_id")
        copied_kind = effect.get("copied_kind", "spell")
        x_value = int(effect.get("x_value", 0))
        existing_targets = tuple(str(t) for t in (effect.get("existing_targets") or ()))
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Unbound Flourishing requires a resolved controller seat")
        if type(copied_item_id) is not str or not copied_item_id:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="There is no copied spell or ability to retarget.",
            )
        continuation = FrozenMap({
            "op": COPY_X_OPERATION,
            "schema_version": 1,
            "player": actor,
            "copied_item_id": copied_item_id,
            "copied_kind": copied_kind,
            "x_value": x_value,
            "existing_targets": existing_targets,
        })
        request = SemanticChoiceRequest(
            prompt=f"Choose new targets for the copied {copied_kind.replace('_', ' ')} (X={x_value}), or keep existing targets.",
            choice=ScalarChoice(
                field_name="decision",
                value_type="str",
                legal_values=("keep_targets", "choose_new_targets"),
            ),
            public_context=FrozenMap({
                "copied_item_id": copied_item_id,
                "copied_kind": copied_kind,
                "x_value": x_value,
                "existing_targets": existing_targets,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        del query
        eff = continuation.effect
        decision = response.get("decision")
        if decision not in ("keep_targets", "choose_new_targets"):
            raise SemanticChoiceError(
                "Must choose 'keep_targets' or 'choose_new_targets' for Unbound Flourishing copy"
            )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": COPY_X_OPERATION,
                    "player": eff["player"],
                    "copied_item_id": eff["copied_item_id"],
                    "copied_kind": eff["copied_kind"],
                    "x_value": eff["x_value"],
                    "existing_targets": eff["existing_targets"],
                    "retarget": decision == "choose_new_targets",
                }),
            )
        )
