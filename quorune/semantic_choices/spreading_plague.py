"""Semantic choice adapter for Spreading Plague mass color-sharing destruction."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.spreading_plague import (
    CAPABILITY,
    HANDLER_ID,
    OPERATION,
    matching_other_creature_refs,
    validate_bound_effect,
)
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation


@dataclass(frozen=True, slots=True)
class SpreadingPlagueChoiceHandler:
    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("105.4", "603.6a", "608.2c", "701.8a", "701.19c")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "event_card", "event_identity", "event_colors", "regeneration_prohibited",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("destroy_selected",)
    replay_fixture: str = "spreading-plague"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave10_three_cards",)

    def prepare(self, effect, context):
        try:
            event_card, event_identity, event_colors, regen_prohibited = validate_bound_effect(effect)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        objects = context.query.objects(zones=("battlefield",))
        refs = matching_other_creature_refs(
            objects,
            event_card=event_card,
            event_identity=event_identity,
            event_colors=event_colors,
        )
        if not refs:
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                auto_continue=AutoContinue("No other creatures share a color with the entering creature."),
            )
        destroy_effect = FrozenMap({
            "op": "destroy_selected",
            "cards": tuple(refs),
            "regeneration_prohibited": regen_prohibited,
        })
        return SemanticChoicePreparation(
            None,
            FrozenMap(effect),
            auto_continue=AutoContinue(
                "Destroy all other creatures sharing a color with the entering creature.",
                prepend_effects=(destroy_effect,),
            ),
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("Spreading Plague destruction has no player choice")
