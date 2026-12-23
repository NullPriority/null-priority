"""Semantic choice handler for Lazav, Dimir Mastermind optional copy trigger."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.lazav_dimir_mastermind import (
    CAPABILITY,
    COPY_HANDLER_ID,
    COPY_OPERATION,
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
class LazavCopyChoiceHandler:
    operation: str = COPY_OPERATION
    handler_id: str = COPY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "707.2", "707.9")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "source_ref", "copied_ref", "copied_name")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("source_ref", "copied_ref", "copied_name")
    mutation_path: tuple[str, ...] = ("copy_overrides",)
    replay_fixture: str = "lazav-dimir-mastermind-graveyard-copy"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_lazav_smithy",)

    def prepare(self, effect, context):
        actor = effect.get("player") or context.actor
        source_ref = effect.get("source_ref")
        copied_ref = effect.get("copied_ref")
        copied_name = effect.get("copied_name", "")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Lazav requires a resolved controller seat")
        if type(source_ref) is not str or not source_ref:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="Lazav is no longer on the battlefield.",
            )
        continuation = FrozenMap({
            "op": COPY_OPERATION,
            "schema_version": 1,
            "player": actor,
            "source_ref": source_ref,
            "copied_ref": copied_ref,
            "copied_name": copied_name,
        })
        request = SemanticChoiceRequest(
            prompt=f"You may have Lazav become a copy of {copied_name or 'that creature card'}.",
            choice=ScalarChoice(field_name="decision", value_type="str", legal_values=("copy", "decline")),
            public_context=FrozenMap({
                "source_ref": source_ref,
                "copied_ref": copied_ref,
                "copied_name": copied_name,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        del query
        eff = continuation.effect
        decision = response.get("decision")
        if decision not in ("copy", "decline"):
            raise SemanticChoiceError("Must choose 'copy' or 'decline' for Lazav")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": COPY_OPERATION,
                    "player": eff["player"],
                    "source_ref": eff["source_ref"],
                    "copied_ref": eff["copied_ref"],
                    "accept": decision == "copy",
                }),
            )
        )
