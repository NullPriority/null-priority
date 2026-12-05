from __future__ import annotations

"""Order each controller's sealed paid subjects before ordinary single-object Connive."""

from dataclasses import dataclass

from ..connive import ConnivingObject
from ..replacement.immutable import FrozenMap
from ..rules.convoked_connive import DEPENDENCIES, GROUPS, OPERATION, bound_connive_step
from .model import (
    AutoContinue, OrderingChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


def _current_group(effect, actor):
    groups = effect.get(GROUPS)
    if (not isinstance(groups, (list, tuple)) or not groups or not groups[0]
            or effect.get("player") != actor):
        raise SemanticChoiceError("The next paid Connive group is unavailable to this controller")
    current = tuple(ConnivingObject.from_dict(row) for row in groups[0])
    by_ref = {row.ref: row for row in current}
    if len(by_ref) != len(current) or any(row.controller != actor for row in current):
        raise SemanticChoiceError("Paid Connive order requires distinct creatures under the issued controller")
    return by_ref, tuple(groups[1:])


def _next_steps(effect, current, remaining, order):
    steps = tuple(FrozenMap(bound_connive_step(current[ref])) for ref in order)
    return (*steps, FrozenMap({
        **effect, GROUPS: remaining, "player": remaining[0][0]["controller"],
    })) if remaining else steps


@dataclass(frozen=True, slots=True)
class ConvokedConniveChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.connive.committed-convoke-order.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "701.50b", "701.50c", "702.51a", "707.10")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("controller", "player", GROUPS)
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("stack", "operation", "objects")
    mutation_path: tuple[str, ...] = ("FixedConniveChoiceHandler", "committed paid Convoke receipt")
    replay_fixture: str = "committed-convokers-connive"
    test_modules: tuple[str, ...] = ("tests.test_fixed_controller_effect_sequences",)

    def prepare(self, effect, context):
        if effect.get("controller") != context.stack_controller:
            raise SemanticChoiceError("Paid Connive lost the resolving spell controller")
        current, remaining = _current_group(effect, context.actor)
        if len(current) == 1:
            return SemanticChoicePreparation(None, FrozenMap(effect), auto_continue=AutoContinue(
                reason="One paid creature connives.", prepend_effects=_next_steps(effect, current, remaining, current),
            ))
        objects = []
        for reference, original in current.items():
            row = context.query.object(reference, zones=("battlefield",))
            label = (row.printed_name if row is not None and row.logical_object_id == original.logical_object_id
                     else "Departed paid creature")
            objects.append({"id": reference, "name": label})
        return SemanticChoicePreparation(SemanticChoiceRequest(
            "Order your paid creatures to connive.", OrderingChoice("cards", tuple(current), visibility="public"),
            FrozenMap({"stack": context.stack_ref, "operation": OPERATION, "objects": objects}),
        ), FrozenMap(effect))

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect.get("player")
        current, remaining = _current_group(effect, actor)
        cards = response.get("cards")
        if (actor not in query.active_seats or set(response) - {"action", "action_id", "cards", "choice_schema"}
                or not isinstance(cards, (list, tuple)) or any(type(ref) is not str for ref in cards)
                or len(cards) != len(current) or set(cards) != set(current)):
            raise SemanticChoiceError("Choose the complete order of the original paid creatures")
        return SemanticChoiceCompletion(prepend_effects=_next_steps(effect, current, remaining, cards))
