"""Choose exactly one card privately before any reflexive target is announced."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.nonland_discard_counters import CAPABILITY, OPERATION, NonlandDiscardIntent
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion


@dataclass(frozen=True, slots=True)
class NonlandDiscardChoice:
    operation: str = OPERATION
    handler_id: str = "choice.discard.nonland-reflexive-counters.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "603.12", "608.2", "701.8")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "schema_version", "_hand", "_stack_ref")
    private_data: tuple[str, ...] = ("controller hand identities",)
    projected_fields: tuple[str, ...] = ("prompt", "cards", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("NonlandDiscardIntent", "QueueReflexiveTriggerIntent")
    replay_fixture: str = "nonland-discard-reflexive-counters"
    test_modules: tuple[str, ...] = ("tests.test_nonland_discard_counters",)

    def prepare(self, effect, context):
        if (set(effect) != {"op", "schema_version", "player"} or effect["op"] != OPERATION
                or type(effect["schema_version"]) is not int or effect["schema_version"] != 1
                or effect["player"] != context.actor or context.actor != context.stack_controller):
            raise SemanticChoiceError("Discard lost its resolving controller")
        rows = sorted(context.query.objects(zones=("hand",), owner=context.actor), key=lambda row: row.ref)
        if not rows:
            return automatic_preparation(continuation_effect=FrozenMap(effect), reason="No cards in hand.")
        choice = ObjectChoice(
            field_name="cards",
            legal_refs=tuple(row.ref for row in rows),
            zones=("hand",),
            visibility="actor_private",
            owner_relation="you",
        )
        request = SemanticChoiceRequest("Discard a card.", choice, public_context=FrozenMap({
            "stack": context.stack_ref, "operation": OPERATION,
            "cards": [{"ref": row.ref, "name": row.printed_name} for row in rows],
        }))
        return SemanticChoicePreparation(request, FrozenMap({
            **effect, "_stack_ref": context.stack_ref, "_hand": {row.ref: row.logical_object_id for row in rows},
        }))

    def complete(self, continuation, response, query):
        effect = continuation.effect
        refs = response.get("cards")
        if (set(effect) != {"op", "schema_version", "player", "_hand", "_stack_ref"}
                or effect["_stack_ref"] != continuation.stack_ref or set(response) - {"action", "action_id", "choice_schema", "cards"}
                or not isinstance(refs, (list, tuple)) or len(refs) != 1 or type(refs[0]) is not str):
            raise SemanticChoiceError("Choose exactly one original hand card")
        row = query.object(refs[0], zones=("hand",))
        if row is None or row.owner != effect["player"] or effect["_hand"].get(refs[0]) != row.logical_object_id:
            raise SemanticChoiceError("The selected hand card changed")
        intent = NonlandDiscardIntent(effect["player"], continuation.stack_ref, row.ref, row.logical_object_id)
        return intent_completion(intent=intent)
