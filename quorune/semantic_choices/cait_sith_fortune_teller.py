"""Semantic choice handler for Cait Sith, Fortune Teller's reflexive +X/+0 trigger."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.cait_sith_fortune_teller import (
    APPLY_FIELD,
    DEPENDENCIES,
    PUMP_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class CaitSithLuckySlotsPumpHandler:
    operation: str = PUMP_OP
    handler_id: str = "choice.effect.cait-sith-lucky-slots-pump.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.12", "611.2a", "613.4c")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "power", "exiled_ref", "stack_ref", "legal_refs")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("modify_power_until_end_of_turn",)
    replay_fixture: str = "cait-sith-fortune-teller"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_p16",)

    def prepare(self, effect, context):
        controller = context.stack_controller
        if (
            effect.get("player") != controller
            or context.actor != controller
            or controller not in context.query.active_seats
            or type(effect.get("power")) is not int
            or effect["power"] < 0
        ):
            raise SemanticChoiceError("Only the resolving controller chooses the target creature for Lucky Slots")
        legal_refs = tuple(sorted(
            row.ref
            for row in context.query.objects(zones=("battlefield",))
            if row.controller == controller and "creature" in row.types
        ))
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No legal creature you control for Lucky Slots pump."),
            )
        power = effect["power"]
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose a creature you control to get +{power}/+0 until end of turn.",
                choice=ScalarChoice("value", legal_refs),
            ),
            continuation_effect=FrozenMap({**effect, "legal_refs": legal_refs}),
        )

    def complete(self, continuation, response, query):
        del query
        effect = continuation.effect
        legal_refs = tuple(effect.get("legal_refs", ()))
        chosen = response.get("value")
        if chosen not in legal_refs:
            raise SemanticChoiceError("Choose a legal creature you control")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": "move",
                    APPLY_FIELD: 1,
                    "target": chosen,
                    "power": effect["power"],
                }),
            )
        )
