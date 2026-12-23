"""Private optional exile after each player's own draw."""
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.targeted_time import HAND, HAND_DEPS
from ..semantic_runtime.intents import ZoneMoveIntent
from .model import (AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
                    SemanticChoicePreparation, SemanticChoiceRequest)
from .model import automatic_preparation, intent_completion, requested_preparation


def _options(query, actor):
    return tuple(sorted((row.ref, row.logical_object_id)
                        for row in query.objects(zones=("hand",), owner=actor)
                        if row.physical_card and row.types and "land" not in row.types))


@dataclass(frozen=True, slots=True)
class HandSuspend:
    operation: str = HAND
    handler_id: str = "choice.hand.suspend-nonland.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "608.2c", "702.62")
    capability_dependencies: tuple[str, ...] = HAND_DEPS
    continuation_fields: tuple[str, ...] = ("player", "_options", "_label", "_source")
    private_data: tuple[str, ...] = ("hand identities",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent", "suspend_selected")
    replay_fixture: str = "reciprocal-hand-suspend"
    test_modules: tuple[str, ...] = ("tests.test_time_travel_precons",)

    def prepare(self, effect, context):
        actor = context.actor
        if dict(effect) != {"op": HAND, "player": actor} or actor not in context.query.active_seats:
            raise SemanticChoiceError("Only the drawing player may suspend a card")
        options = _options(context.query, actor)
        if not options:
            return automatic_preparation(continuation_effect=FrozenMap(effect), reason="No nonland cards")
        return requested_preparation(
            prompt="You may exile a nonland card from your hand with time counters equal to its mana value.",
            choice=ObjectChoice("card", tuple(ref for ref, _ in options), ("hand",), minimum=0,
                                maximum=1, optional=True, visibility="actor_private", owner_relation="actor"),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": HAND}),
            continuation_effect=FrozenMap({**effect, "_options": options, "_label": context.stack_label,
                                          "_source": context.source_ref or context.stack_ref}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect["player"]
        stack = query.stack_object(continuation.stack_ref)
        if (stack is None or stack.controller != continuation.semantic_frame.controller or effect["op"] != HAND
                or actor not in query.active_seats or effect["_options"] != _options(query, actor)):
            raise SemanticChoiceError("The hand or resolving spell has changed")
        ref = response.get("card")
        if ref in (None, ""):
            return SemanticChoiceCompletion()
        if type(ref) is not str or ref not in dict(effect["_options"]):
            raise SemanticChoiceError("Choose an offered nonland card")
        row = query.object(ref, zones=("hand",))
        suffix = row.logical_object_id.removeprefix(row.object_id + "@")
        if not suffix.isdecimal() or not row.logical_object_id.startswith(row.object_id + "@"):
            raise SemanticChoiceError("Invalid hand incarnation")
        return intent_completion(
            intent=ZoneMoveIntent(
                actor, ref, ("hand",), "exile", effect["_label"], owned_only=True,
                expected_zone_change_counter=int(suffix), suspend_source=effect["_source"]),
        )
