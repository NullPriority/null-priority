"""Choose four counter placements among the target player's current creatures and Vehicles."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.reanimation_counter_allocation import (
    CAPABILITY, COUNTER, OPERATION, TOTAL, VERSION, validate_resolution_counter_allocation,
)
from ..semantic_runtime.intents import PlaceCountersOnTargetsIntent
from .model import (
    AutoContinue, DistributionChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


_ALLOCATION = "counter_allocation"
_INSTRUCTION_FIELDS = {"op", "schema_version", "target"}
_RESPONSE_FIELDS = {_ALLOCATION, "action", "action_id", "a", "cap", "reason", "plan", "next", "choice_schema", "label"}


def _recipients(query, target):
    return {
        row.ref: row.logical_object_id for row in query.objects(zones=("battlefield",), controller=target)
        if "creature" in row.types or "vehicle" in row.subtypes
    }


def _validate_instruction(effect, actor, query):
    if (set(effect) != _INSTRUCTION_FIELDS or effect.get("op") != OPERATION
            or type(effect.get("schema_version")) is not int or effect["schema_version"] != VERSION
            or actor not in query.active_seats or effect.get("target") not in query.active_seats):
        raise SemanticChoiceError("Counter allocation requires its live actor and target player")


@dataclass(frozen=True, slots=True)
class PlayerCounterAllocationHandler:
    operation: str = OPERATION
    handler_id: str = "choice.counter.player-creature-vehicle-allocation.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("CR 115.10", "CR 122.1", "CR 608.2b", "CR 608.2c", "CR 608.2d")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "target", "recipients")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "target")
    mutation_path: tuple[str, ...] = ("PlaceCountersOnTargetsIntent", "resolve_counter_placement_targets")
    replay_fixture: str = "player-creature-vehicle-counter-allocation"
    test_modules: tuple[str, ...] = ("tests.test_ordinary_saddle",)

    def prepare(self, effect, context):
        _validate_instruction(effect, context.actor, context.query)
        recipients = _recipients(context.query, effect["target"])
        if not recipients:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("The target player controls no creatures or Vehicles"),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Distribute four +1/+1 counters among the target player's creatures and Vehicles.",
                choice=DistributionChoice(_ALLOCATION, tuple(sorted(recipients)), exact_total=TOTAL, minimum_each=1),
                public_context=FrozenMap({"stack": context.stack_ref, "operation": OPERATION, "target": effect["target"]}),
            ),
            continuation_effect=FrozenMap({**effect, "recipients": recipients}),
        )

    def complete(self, continuation, response, query):
        sealed = continuation.effect
        actor = continuation.semantic_frame.controller
        instruction = {key: value for key, value in sealed.items() if key != "recipients"}
        _validate_instruction(instruction, actor, query)
        stack = query.stack_object(continuation.stack_ref)
        recipients = sealed.get("recipients")
        allocation = response.get(_ALLOCATION)
        if (stack is None or stack.controller != actor or not isinstance(recipients, Mapping)
                or set(response) - _RESPONSE_FIELDS or not isinstance(allocation, Mapping)):
            raise SemanticChoiceError("Choose from the original live counter recipients")
        refs = tuple(sorted(allocation))
        try:
            shares = validate_resolution_counter_allocation(
                allocation, refs=refs, counter_name=COUNTER, amount=1, maximum_targets=TOTAL, version=VERSION,
            )
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        current = _recipients(query, instruction["target"])
        if any(ref not in recipients or ref not in current or current[ref] != recipients[ref] for ref in refs):
            raise SemanticChoiceError("A chosen counter recipient changed before the placement")
        return SemanticChoiceCompletion(intents=(PlaceCountersOnTargetsIntent(
            actor=actor, object_refs=refs, maximum_targets=TOTAL, counter_name=COUNTER, amount=1,
            reason="Distribute +1/+1 counters", source_ref=continuation.stack_ref,
            target_shares=shares, resolution_allocation_version=VERSION,
        ),))
