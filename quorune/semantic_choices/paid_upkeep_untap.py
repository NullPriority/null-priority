"""Resolve the upkeep participant's private choice before a simultaneous untap."""

from dataclasses import dataclass
from ..replacement.immutable import FrozenMap, immutable_fingerprint
from ..rules.paid_upkeep_untap import OPERATION, REQUIREMENTS, effect as instruction, eligible
from ..semantic_runtime.intents import PayManaCostIntent, SetPermanentsTappedIntent
from .model import (AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
                    SemanticChoicePreparation, SemanticChoiceRequest)
from .model import automatic_preparation, requested_preparation


def _members(query, actor):
    rows = (row for row in query.objects(zones=("battlefield",)) if eligible(row, actor))
    return {row.ref: row for row in sorted(rows, key=lambda row: row.ref)}


@dataclass(frozen=True, slots=True)
class PaidUntapHandler:
    operation: str = OPERATION
    handler_id: str = "choice.upkeep.paid-creature-untap.v1"
    schema_version: int = 1
    rule_references: tuple = ("118.3", "608.2d", "608.2g", "701.26b")
    capability_dependencies: tuple = REQUIREMENTS
    continuation_fields: tuple = ("player", "schema_version", "generic_per_creature", "excluded_keyword",
                                  "_legal_objects", "_choice_actor")
    private_data: tuple = ()
    projected_fields: tuple = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple = ("PayManaCostIntent", "SetPermanentsTappedIntent")
    replay_fixture: str = "paid-creature-untap-upkeep"
    test_modules: tuple = ("tests.test_type_restricted_untaps",)

    def prepare(self, effect, context):
        actor = context.actor
        if (actor not in context.query.active_seats
                or immutable_fingerprint(effect) != immutable_fingerprint(instruction(actor))):
            raise SemanticChoiceError("Paid untap requires the original upkeep participant and price")
        rows = _members(context.query, actor)
        maximum = sum(context.query.cost_is_affordable(actor, {"GENERIC": 2*n}) for n in range(1, len(rows)+1))
        if not maximum:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="No eligible creatures can be paid for.",
            )
        return requested_preparation(
            prompt="Choose tapped creatures without flying to untap. Pay {2} for each.",
            choice=ObjectChoice(field_name="objects", legal_refs=tuple(rows), zones=("battlefield",),
                                minimum=0, maximum=maximum, optional=True),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": OPERATION,
                "objects": [{"id": ref, "name": row.printed_name} for ref, row in rows.items()]}),
            continuation_effect=FrozenMap({**effect, "_choice_actor": actor,
                "_legal_objects": {ref: row.logical_object_id for ref, row in rows.items()}}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect.get("_choice_actor")
        rows = _members(query, actor)
        expected = {**instruction(actor), "_choice_actor": actor,
                    "_legal_objects": {ref: row.logical_object_id for ref, row in rows.items()}}
        refs = response.get("objects")
        if (actor not in query.active_seats or immutable_fingerprint(effect) != immutable_fingerprint(expected)
                or not isinstance(refs, (tuple, list)) or any(type(v) is not str or v not in rows for v in refs)
                or len(set(refs)) != len(refs)):
            raise SemanticChoiceError("Choose distinct eligible creatures from the current upkeep")
        if not refs:
            return SemanticChoiceCompletion()
        cost = FrozenMap({"GENERIC": 2*len(refs)})
        if not query.cost_is_affordable(actor, cost):
            raise SemanticChoiceError("Cannot afford the chosen creatures")
        payment = PayManaCostIntent(actor=actor, player=actor, requirements=cost, reason=continuation.note or "Paid upkeep untap",
            event_code="optional_cost.paid", message=f"{actor} paid {2*len(refs)} mana.",
            details=FrozenMap({"cost": cost, "stack": continuation.stack_ref}))
        return SemanticChoiceCompletion(intents=(payment, SetPermanentsTappedIntent(
            object_refs=tuple(refs), actor=actor, tapped=False, reason=continuation.note or "Paid upkeep untap")))
