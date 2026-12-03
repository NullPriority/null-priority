"""Closed source and submitted intents for one time-counter action."""
from collections.abc import Mapping
from dataclasses import dataclass

from .replacement.immutable import FrozenMap, thaw_value

TIME_TRAVEL_OPERATION = "time_travel"
TIME_TRAVEL_CAPABILITY = "keyword_action.time_travel.fixed"
TIME_TRAVEL_MECHANIC = "fixed-time-travel"
TIME_TRAVEL_TEMPLATE = "fixed-time-travel-v1"
COMBAT_TIME_TRAVEL_MECHANIC = "source-combat-time-travel"
COMBAT_TIME_TRAVEL_CAPABILITY = "keyword_action.time_travel.source_combat_damage"
TIME_TRAVEL_INSTRUCTION = FrozenMap({"op": TIME_TRAVEL_OPERATION, "player": "$controller", "schema_version": 1})
TIME_TRAVEL_SUBJECTS = "_time_travel_subjects"
TIME_TRAVEL_CHOICES = ("add", "remove")


@dataclass(frozen=True, slots=True)
class TimeTravelSubject:
    ref: str
    object_id: str
    logical_object_id: str
    zone: str
    counters: int

    def __post_init__(self):
        if (
            any(type(value) is not str or not value for value in (self.ref, self.object_id, self.logical_object_id))
            or self.zone not in {"battlefield", "exile"}
            or type(self.counters) is not int or self.counters <= 0
        ):
            raise ValueError("Time travel requires an exact public object with a time counter")

    def to_dict(self):
        return {"ref": self.ref, "object_id": self.object_id, "logical_object_id": self.logical_object_id,
                "zone": self.zone, "counters": self.counters}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"ref", "object_id", "logical_object_id", "zone", "counters"}:
            raise ValueError("Time-travel subjects have a closed shape")
        return cls(**value)


def time_travel_subjects(value):
    if not isinstance(value, (list, tuple)):
        raise ValueError("Time travel requires a sequence of offered objects")
    subjects = tuple(TimeTravelSubject.from_dict(row) for row in value)
    if tuple(row.ref for row in subjects) != tuple(sorted({row.ref for row in subjects})):
        raise ValueError("Time-travel subjects must have distinct ordered references")
    if len({row.object_id for row in subjects}) != len(subjects):
        raise ValueError("Time-travel subjects must be physically distinct")
    return subjects


@dataclass(frozen=True, slots=True)
class TimeTravelIntent:
    actor: str
    stack_ref: str
    reason: str
    subjects: tuple[TimeTravelSubject, ...]
    choices: FrozenMap
    replacement_selections: tuple = ()

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.actor, self.stack_ref, self.reason)):
            raise ValueError("Time travel requires its original stack and resolving controller")
        if not isinstance(self.subjects, tuple) or any(not isinstance(row, TimeTravelSubject) for row in self.subjects):
            raise ValueError("Time travel requires its exact offered objects")
        time_travel_subjects(tuple(row.to_dict() for row in self.subjects))
        if not isinstance(self.choices, Mapping) or not self.choices:
            raise ValueError("A time-travel mutation requires at least one choice")
        offered_refs = {row.ref for row in self.subjects}
        if any(ref not in offered_refs or choice not in TIME_TRAVEL_CHOICES
               for ref, choice in self.choices.items()):
            raise ValueError("Choose one counter direction only for originally offered objects")
        object.__setattr__(self, "choices", FrozenMap(self.choices))
        if not isinstance(self.replacement_selections, tuple):
            raise ValueError("Time-travel replacements must remain a sequence")
        object.__setattr__(self, "replacement_selections", tuple(
            FrozenMap(value) if isinstance(value, Mapping) else value for value in self.replacement_selections
        ))

    def identity(self):
        return {"schema_version": 1, "actor": self.actor, "stack_ref": self.stack_ref, "reason": self.reason,
                "subjects": [row.to_dict() for row in self.subjects], "choices": thaw_value(self.choices)}

    @classmethod
    def from_identity(cls, value):
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "actor", "stack_ref", "reason", "subjects", "choices"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
        ):
            raise ValueError("Time travel has a closed version-one replacement identity")
        return cls(value["actor"], value["stack_ref"], value["reason"],
                   time_travel_subjects(value["subjects"]), value["choices"])
