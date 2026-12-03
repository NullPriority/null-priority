"""The resolving controller chooses individual changes in one ordinary object map."""
from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..time_travel_model import (
    TIME_TRAVEL_CAPABILITY, TIME_TRAVEL_CHOICES, TIME_TRAVEL_INSTRUCTION,
    TIME_TRAVEL_OPERATION, TIME_TRAVEL_SUBJECTS, TimeTravelIntent, time_travel_subjects,
)
from .model import (
    AutoContinue, DecisionMapChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


def _choice_scope(effect, actor, query):
    raw = {key: value for key, value in effect.items() if key != TIME_TRAVEL_SUBJECTS}
    if (
        type(raw.get("schema_version")) is not int
        or FrozenMap(raw) != FrozenMap({**TIME_TRAVEL_INSTRUCTION, "player": actor})
        or actor not in query.active_seats
    ):
        raise ValueError("Time travel needs its original resolving controller")
    subjects = time_travel_subjects(effect[TIME_TRAVEL_SUBJECTS])
    rows = tuple(query.object(subject.ref, zones=(subject.zone,)) for subject in subjects)
    for subject, row in zip(subjects, rows, strict=True):
        if (
            row is None or row.object_id != subject.object_id or row.logical_object_id != subject.logical_object_id
            or row.counters.get("time", 0) != subject.counters
            or (subject.zone == "battlefield" and (row.controller != actor or row.phased_out))
            or (subject.zone == "exile" and (row.owner != actor or row.face_down or not row.physical_card))
        ):
            raise ValueError("A time-travel choice changed before it was committed")
    return subjects, rows


@dataclass(frozen=True, slots=True)
class TimeTravelChoiceHandler:
    operation: str = TIME_TRAVEL_OPERATION
    handler_id: str = "choice.public.time-travel.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "608.2c", "701.56a", "702.62")
    capability_dependencies: tuple[str, ...] = (TIME_TRAVEL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "schema_version", TIME_TRAVEL_SUBJECTS)
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("TimeTravelIntent", "commit_counter_changes")
    replay_fixture: str = "time-travel-mixed-counter-placement"
    test_modules: tuple[str, ...] = ("tests.test_cast_spell_suspend",)

    def prepare(self, effect, context):
        try:
            if context.actor != context.stack_controller:
                raise ValueError("Only the resolving controller chooses their time travel")
            subjects, rows = _choice_scope(effect, context.actor, context.query)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        frozen = FrozenMap(effect)
        if not subjects:
            return SemanticChoicePreparation(
                request=None, continuation_effect=frozen,
                auto_continue=AutoContinue("No eligible objects have time counters"),
            )
        refs = tuple(subject.ref for subject in subjects)
        choice = DecisionMapChoice(
            "changes", refs, 0, TIME_TRAVEL_CHOICES,
            companion_schema=FrozenMap({"options": [
                {"value": "add", "label": "Add a time counter"},
                {"value": "remove", "label": "Remove a time counter"},
            ]}),
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Add or remove one time counter on any of these objects.",
                choice=choice,
                public_context=FrozenMap({
                    "stack": context.stack_ref, "operation": self.operation,
                    "objects": [{"id": row.ref, "name": row.printed_name} for row in rows],
                }),
            ),
            continuation_effect=frozen,
        )

    def complete(self, continuation, response, query):
        try:
            actor = continuation.semantic_frame.controller
            subjects, _rows = _choice_scope(continuation.effect, actor, query)
            if set(response) - {"changes", "action", "choice_schema"}:
                raise ValueError("A time-travel response contains unsupported fields")
            choices = response.get("changes", {})
            if not isinstance(choices, Mapping):
                raise ValueError("Time-travel decisions must be an object map")
            if not choices:
                return SemanticChoiceCompletion()
            stack = query.stack_object(continuation.stack_ref)
            if stack is None or stack.controller != actor:
                raise ValueError("The original time-travel action is unavailable")
            intent = TimeTravelIntent(actor, stack.ref, stack.label, subjects, FrozenMap(choices))
            return SemanticChoiceCompletion(intents=(intent,))
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
