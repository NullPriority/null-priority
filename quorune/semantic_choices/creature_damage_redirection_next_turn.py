"""Choose a creature you control for Ascent of the Worthy chapters I/II damage redirection."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.ascent_of_the_worthy import (
    CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY,
    REDIRECTION_OP,
    redirection_create_effect,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_creatures(query, actor: str):
    return [
        row
        for row in query.objects(zones=("battlefield",), controller=actor)
        if not row.phased_out and "creature" in row.types
    ]


@dataclass(frozen=True, slots=True)
class CreatureDamageRedirectionNextTurnChoiceHandler:
    operation: str = REDIRECTION_OP
    handler_id: str = "choice.damage.creature-redirection-next-turn.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2h", "614.1a", "614.9")
    capability_dependencies: tuple[str, ...] = (CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version",)
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("create_damage_redirection",)
    replay_fixture: str = "ascent-creature-redirection-next-turn"
    test_modules: tuple[str, ...] = ("tests.test_p1_res2a_ascent_of_the_worthy",)

    def prepare(self, effect, context):
        if (
            set(effect) != {"op", "schema_version"}
            or effect.get("op") != REDIRECTION_OP
            or type(effect.get("schema_version")) is not int
            or effect["schema_version"] != 1
        ):
            raise SemanticChoiceError("Creature damage redirection choice is malformed")
        if context.actor not in context.query.active_seats or context.actor != context.stack_controller:
            raise SemanticChoiceError("Only the resolving controller chooses the creature")
        rows = _eligible_creatures(context.query, context.actor)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Controller controls no creatures to redirect damage to."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a creature you control to receive redirected damage until your next turn.",
                choice=ObjectChoice(
                    "permanent",
                    tuple(row.ref for row in rows),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": REDIRECTION_OP,
                    "objects": [{"id": row.ref, "name": row.printed_name} for row in rows],
                }),
            ),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        actor = continuation.semantic_frame.controller
        if actor not in query.active_seats:
            raise SemanticChoiceError("Controller is no longer active")
        chosen_ref = response.get("card")
        rows = _eligible_creatures(query, actor)
        row = next((r for r in rows if r.ref == chosen_ref), None)
        if row is None:
            raise SemanticChoiceError("Chosen permanent is not a creature you control on the battlefield")
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(redirection_create_effect(row)),),
        )
