"""Turn-local identity and ordering for additional end steps."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace


from quorune.native_rules import translated_wire as _generated_wire

ADDITIONAL_END_STEPS_FIELD = "additional_end_steps"
END_STEP_INSTANCE_FIELD = "end_step_instance"
END_STEP_BOUNDARY = ("ending", "end_step")
ADDITIONAL_END_STEP_OPERATION = "schedule_additional_end_step"
ADDITIONAL_END_STEP_CAPABILITY = "turn.step.additional_end_after_current"


@dataclass(frozen=True, slots=True)
class EndStepInstance:
    turn_sequence: int
    ordinal: int
    insertion_id: int

    def to_dict(self) -> dict[str, int]:
        if type(self) is EndStepInstance:
            native = _generated_wire("wire_end_step_instance", self)
            if native is not None:
                return native
        return {
            "turn_sequence": self.turn_sequence,
            "ordinal": self.ordinal,
            "insertion_id": self.insertion_id,
        }


@dataclass(frozen=True, slots=True)
class AdditionalEndSteps:
    turn_sequence: int
    entered: tuple[int, ...] = (0,)
    pending: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if type(self.turn_sequence) is not int or self.turn_sequence < 1:
            raise ValueError("Additional end steps require an actual turn sequence")
        identifiers = (*self.entered, *self.pending)
        if (
            not self.entered
            or self.entered[0] != 0
            or any(type(value) is not int for value in identifiers)
            or sorted(identifiers) != list(range(len(identifiers)))
        ):
            raise ValueError("Additional end steps require a complete unique insertion order")

    @property
    def current(self) -> EndStepInstance:
        return EndStepInstance(self.turn_sequence, len(self.entered), self.entered[-1])

    def queue_one(self) -> AdditionalEndSteps:
        insertion_id = len(self.entered) + len(self.pending)
        # CR 500.9 inserts the newest step directly after the current one.
        return replace(self, pending=(insertion_id, *self.pending))

    def enter_next(self) -> AdditionalEndSteps:
        if not self.pending:
            raise ValueError("The additional end-step queue is empty")
        next_id, *remaining = self.pending
        return replace(self, entered=(*self.entered, next_id), pending=tuple(remaining))

    def to_dict(self) -> dict:
        if type(self) is AdditionalEndSteps:
            native = _generated_wire("wire_additional_end_steps", self)
            if native is not None:
                return native
        return {
            "schema_version": 1,
            "turn_sequence": self.turn_sequence,
            "entered": list(self.entered),
            "pending": list(self.pending),
        }


def decode_additional_end_steps(state: Mapping) -> AdditionalEndSteps | None:
    if ADDITIONAL_END_STEPS_FIELD not in state:
        return None
    value = state[ADDITIONAL_END_STEPS_FIELD]
    if (
        not isinstance(value, Mapping)
        or set(value) != {"schema_version", "turn_sequence", "entered", "pending"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or type(value["entered"]) is not list
        or type(value["pending"]) is not list
        or value["turn_sequence"] != state.get("turn_sequence")
        or (state.get("phase"), state.get("step")) != END_STEP_BOUNDARY
    ):
        raise ValueError("Additional end steps do not match the recorded turn and step")
    result = AdditionalEndSteps(value["turn_sequence"], tuple(value["entered"]), tuple(value["pending"]))
    if len(result.entered) == 1 and not result.pending:
        raise ValueError("An ordinary end step without insertions carries no additional step schedule")
    return result


def current_end_step(state) -> EndStepInstance | None:
    if (state.phase, state.step) != END_STEP_BOUNDARY or state.turn_sequence <= 0:
        return None
    schedule = state.additional_end_steps
    if schedule is None:
        return EndStepInstance(state.turn_sequence, 1, 0)
    if schedule.turn_sequence != state.turn_sequence:
        raise ValueError("The additional end-step schedule belongs to another turn")
    return schedule.current


@dataclass(frozen=True, slots=True)
class ScheduleAdditionalEndStepIntent:
    actor: str
    stack_ref: str

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (self.actor, self.stack_ref)):
            raise ValueError("Additional end-step scheduling requires a resolving source")
