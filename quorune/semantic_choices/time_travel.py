"""CR 701.56a. Host-side resolution of an already authorized time travel action."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from .. import suspend
from ..counter_placement import (
    CounterPlacementRequest,
    finish_counter_placement_commit,
    plan_prepared_counter_placement_commit,
    prepare_counter_placements,
    validate_counter_placement_commit,
)
from ..counter_removal import CounterRemoval, commit_counter_removals, plan_counter_removals
from ..counter_state import apply_counter_changes
from .model import DecisionMapChoice, SemanticChoiceError, SemanticChoiceRequest

if TYPE_CHECKING:
    from ..engine import CommanderEngine


@dataclass(frozen=True, slots=True)
class _Subject:
    ref: str
    object_id: str
    incarnation: str
    zone: str
    count: int


def _eligible(host: CommanderEngine, actor: str) -> tuple[_Subject, ...]:
    result = []
    for card in host.state.cards.values():
        if card.zone == "battlefield":
            if card.controller != actor or card.phased_out:
                continue
        elif card.zone == "exile":
            if card.owner != actor or card.object_kind != "card" or card.face_down:
                continue
        else:
            continue
        count = card.counters.get("time", 0)
        if type(count) is not int or count < 0:
            raise SemanticChoiceError("Invalid time counter count")
        if not count:
            continue
        if card.zone == "exile" and suspend.suspended_card_spec(host, card) is None:
            continue
        result.append(_Subject(card.ref, card.object_id, card.logical_object_id, card.zone, count))
    if len({item.ref for item in result}) != len(result):
        raise SemanticChoiceError("Ambiguous time travel reference")
    return tuple(sorted(result, key=lambda item: item.ref))


@dataclass(frozen=True, slots=True)
class TimeTravelChoice:
    """Server-only snapshot. Only committed decisions are added to the game log."""

    actor: str
    source_ref: str | None
    revision: int
    event_sequence: int
    subjects: tuple[_Subject, ...]

    @classmethod
    def prepare(
        cls, host: CommanderEngine, actor: str, effect: Mapping[str, Any], *, source_ref: str | None,
    ) -> TimeTravelChoice:
        if (type(actor) is not str or actor not in host.active_seats
                or effect != {"op": "time_travel", "player": actor}):
            raise SemanticChoiceError("Invalid time travel effect or player")
        if source_ref is not None and (type(source_ref) is not str or not source_ref):
            raise SemanticChoiceError("Invalid time travel source")
        return cls(actor, source_ref, host.state.revision, host.state.event_sequence,
                   _eligible(host, actor))

    def request_for(self, viewer: str) -> dict[str, Any] | None:
        if viewer != self.actor or not self.subjects:
            return None
        return SemanticChoiceRequest(
            prompt="Choose any number of objects and add or remove one time counter on each.",
            choice=DecisionMapChoice(
                field_name="decisions",
                legal_refs=tuple(row.ref for row in self.subjects),
                required=0,
                legal_values=("add", "remove"),
            ),
        ).payload()

    def commit(
        self, host: CommanderEngine, actor: str, decisions: Mapping[str, str], *,
        selections: Sequence[str | None | Mapping[str, Any]] = (),
    ) -> None:
        """Consume a sparse decision map once, including an explicitly empty map."""
        if actor != self.actor or actor not in host.active_seats:
            raise SemanticChoiceError("Wrong time travel player")
        if not isinstance(decisions, Mapping):
            raise SemanticChoiceError("Expected a time travel decision map")
        entries = tuple(decisions.items())
        legal = {row.ref for row in self.subjects}
        if any(type(ref) is not str or ref not in legal or type(value) is not str
               or value not in ("add", "remove") for ref, value in entries):
            raise SemanticChoiceError("Illegal time travel selection")
        signs = dict(entries)
        if len(signs) != len(entries):
            raise SemanticChoiceError("Duplicate time travel selection")
        if (host.state.revision != self.revision or host.state.event_sequence != self.event_sequence
                or _eligible(host, actor) != self.subjects):
            raise SemanticChoiceError("Stale time travel snapshot")

        additions = tuple(
            CounterPlacementRequest("permanent", row.object_id, "time", 1, actor, self.source_ref)
            for row in self.subjects if signs.get(row.ref) == "add"
        )
        removals = tuple(
            CounterRemoval(row.object_id, "time", 1, expected_zone=row.zone,
                           expected_logical_object_id=row.incarnation)
            for row in self.subjects if signs.get(row.ref) == "remove"
        )
        if selections and not additions:
            raise SemanticChoiceError("No placements for time travel replacement choices")

        with host.transaction():
            removal = plan_counter_removals(host, removals) if removals else None
            placement = None
            if additions:
                prepared = prepare_counter_placements(host, additions, selections=selections)
                placement = plan_prepared_counter_placement_commit(host, prepared)
                validate_counter_placement_commit(host, placement)
                # Apply before removal dispatch, but publish only after both sets
                # have changed. Both plans were computed against the same state.
                transitions = apply_counter_changes(host, placement.state_plan)
            if removal is not None:
                # The counter owner dispatches both printed and granted Suspend.
                commit_counter_removals(host, removal)
            if placement is not None:
                finish_counter_placement_commit(host, placement, transitions, reason="Time travel")
            host._log(actor, "keyword_action.time_travel.chosen", f"{actor} time traveled.",
                      {"decisions": dict(sorted(entries))})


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


def needs_time_travel_choice(effect: Mapping[str, Any]) -> bool:
    """Only the initial instruction needs a choice before typed lowering."""
    return effect.get("op") == "time_travel" and "decisions" not in effect


@dataclass(frozen=True, slots=True)
class TimeTravelHandler:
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
