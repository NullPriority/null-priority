"""Bind one public creature snapshot before its stat and counter operations."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.creature_stat_counter_set import (
    CAPABILITY, OPERATION, capture_other_controlled_creatures, make_stat_counter_set_followups,
)
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation
from .model import automatic_preparation


@dataclass(frozen=True, slots=True)
class OtherCreatureStatCounterSetHandler:
    operation: str = OPERATION
    handler_id: str = "choice.state.other-creature-stat-counter-set.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2c", "CR 611.2c", "CR 714.2")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("modify_all_matching_permanents_until_end_of_turn", "PlaceCountersOnTargetsIntent")
    replay_fixture: str = "other-creature-stat-counter-set"
    test_modules: tuple[str, ...] = ("tests.test_creature_saga_stat_counter_set",)

    def prepare(self, effect, context):
        if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
            raise SemanticChoiceError("The Saga chapter needs its original resolving controller")
        members = capture_other_controlled_creatures(
            context.query.objects(zones=("battlefield",), controller=context.actor), context.source_logical_object_id,
        )
        try:
            effects = make_stat_counter_set_followups(effect, members, context.source_ref or context.stack_ref)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="Apply the stat and counter results to the retained creature set",
            prepend_effects=effects,
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("The public creature-set result has no player choice")
