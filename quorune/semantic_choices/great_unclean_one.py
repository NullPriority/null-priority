"""Semantic choice adapter for Great Unclean One comparative-life token creation."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.great_unclean_one import (
    CAPABILITY,
    HANDLER_ID,
    OPERATION,
    opponents_with_less_life,
    validate_token_effect,
)
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation


@dataclass(frozen=True, slots=True)
class GreatUncleanOneChoiceHandler:
    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.6", "119.3", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "name", "power", "toughness", "color", "subtype",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("create_token",)
    replay_fixture: str = "great-unclean-one"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave10_three_cards",)

    def prepare(self, effect, context):
        try:
            data = validate_token_effect(effect)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        controller = context.actor
        count = opponents_with_less_life(context.query, controller)
        if count <= 0:
            return SemanticChoicePreparation(
                None,
                FrozenMap(data),
                auto_continue=AutoContinue("No opponent has less life than you."),
            )
        token_effect = FrozenMap({
            "op": "create_token",
            "controller": controller,
            "quantity": count,
            "name": data["name"],
            "characteristics": {
                "type_line": f"Token Creature — {data['subtype']}",
                "colors": [data["color"]],
                "power": data["power"],
                "toughness": data["toughness"],
            },
        })
        return SemanticChoicePreparation(
            None,
            FrozenMap(data),
            auto_continue=AutoContinue(
                f"Create {count} {data['name']} token(s).",
                prepend_effects=(token_effect,),
            ),
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("Comparative-life token creation has no player choice")
