"""One public decision per eligible subject, with no changes until all are chosen."""
from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.time_travel import CAPABILITY, TimeTravelIntent
from .model import (
    AutoContinue, DecisionMapChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)

OPTIONS = ("add", "remove", "keep")


@dataclass(frozen=True, slots=True)
class TimeTravelChoice:
    operation: str = "time_travel"
    handler_id: str = "choice.counter.time_travel.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 702.62", "CR 608.2c")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("_subjects", "_source_ref")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("stack", "operation", "options")
    mutation_path: tuple[str, ...] = ("TimeTravelIntent", "execute_time_travel")
    replay_fixture: str = "time-travel-precons"
    test_modules: tuple[str, ...] = ("tests.test_time_travel_precons",)

    def prepare(self, effect, context):
        if (dict(effect) != {"op": self.operation} or context.actor != context.stack_controller
                or context.actor not in context.query.active_seats):
            raise SemanticChoiceError("Only the resolving controller can time travel")
        subjects = context.query.time_travel_subjects
        refs = tuple(row[0] for row in subjects)
        if not refs:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("No eligible time counters"),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Add or remove one time counter, or keep the current number, for each object.",
                choice=DecisionMapChoice("decisions", refs, len(refs), OPTIONS),
                public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation, "options": refs}),
            ),
            continuation_effect=FrozenMap({**effect, "_subjects": subjects, "_source_ref": context.source_ref}),
        )

    def complete(self, continuation, response, query):
        actor = continuation.semantic_frame.controller
        stack = query.stack_object(continuation.stack_ref)
        subjects = query.time_travel_subjects
        refs = tuple(row[0] for row in subjects)
        answers = response.get("decisions")
        if (stack is None or stack.controller != actor or actor not in query.active_seats
                or not subjects or subjects != continuation.effect.get("_subjects")
                or continuation.effect.get("op") != self.operation
                or not isinstance(answers, Mapping) or set(answers) != set(refs)
                or any(value not in OPTIONS for value in answers.values())):
            raise SemanticChoiceError("Invalid or stale time travel decisions")
        return SemanticChoiceCompletion(intents=(TimeTravelIntent(
            actor, continuation.effect["_source_ref"], subjects, tuple(answers[ref] for ref in refs),
        ),))
