from __future__ import annotations

"""Durable recurrence evidence for proven mandatory linked actions."""

from dataclasses import dataclass
from typing import Mapping


LINKED_EXILE_LOOP_FAMILY = "linked_exile"
RECEIVED_DAMAGE_LOOP_FAMILY = "received_damage"
_FAMILIES = frozenset({LINKED_EXILE_LOOP_FAMILY, RECEIVED_DAMAGE_LOOP_FAMILY})


@dataclass(frozen=True, slots=True)
class LoopDecision:
    draw: bool
    diverging_seat: str | None = None


@dataclass(frozen=True, slots=True)
class LoopTrace:
    """Private choices within one certified recurrence (CR 733.3–6).

    Only independent actions by participants count toward divergence.
    An unrelated response breaks the proof and clears the watch instead.
    Each unless answer records whether the player chose B.
    """

    independent_actors: tuple[str, ...] = ()
    unless_answers: tuple[tuple[str, bool], ...] = ()

    def __post_init__(self):
        if (type(self.independent_actors) is not tuple
                or any(type(actor) is not str or not actor for actor in self.independent_actors)
                or type(self.unless_answers) is not tuple
                or any(type(row) is not tuple or len(row) != 2 or type(row[0]) is not str
                       or not row[0] or type(row[1]) is not bool for row in self.unless_answers)):
            raise ValueError("A loop trace requires named actors and resolved unless choices")

    def to_dict(self):
        return {"independent_actors": list(self.independent_actors),
                "unless_answers": [list(row) for row in self.unless_answers]}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"independent_actors", "unless_answers"}
                or type(value["independent_actors"]) is not list or type(value["unless_answers"]) is not list
                or any(type(row) is not list for row in value["unless_answers"])):
            raise ValueError("Malformed private loop trace")
        return cls(tuple(value["independent_actors"]), tuple(tuple(row) for row in value["unless_answers"]))

    def adjudicate(self, *, turn_order, active_player) -> LoopDecision:
        from .turn_priority_model import apnap_participants

        # Validate physical order even for mandatory draws and voluntary exits.
        turn_order = tuple(turn_order)
        order = apnap_participants(turn_order, turn_order, active_player)
        if (any(actor not in turn_order for actor in self.independent_actors)
                or any(actor not in turn_order for actor, _ in self.unless_answers)):
            raise ValueError("Unknown loop participant")
        if any(chosen for _, chosen in self.unless_answers):
            return LoopDecision(False)
        if not self.independent_actors:
            return LoopDecision(True)
        involved = tuple(seat for seat in order if seat in self.independent_actors)
        if active_player is None or len(involved) < 2:
            raise ValueError("Fragmented recurrence needs an active seat and multiple participants")
        return LoopDecision(False, involved[0])


@dataclass(frozen=True, slots=True)
class MandatoryLinkedLoopWatch:
    """Bounded recurrence evidence for ordinary forced linked triggers."""

    anchor: str | None = None
    cursor: str | None = None
    stride: int = 1
    distance: int = 0
    schema_version: int = 1
    family: str | None = None

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version not in (1, 2):
            raise ValueError("Unsupported mandatory loop witness schema")
        if self.schema_version == 2 and self.anchor is not None:
            if type(self.family) is not str or self.family not in _FAMILIES:
                raise ValueError("An active mandatory loop witness requires a proof family")
        elif self.family is not None:
            raise ValueError("Only an active version-two loop witness carries a proof family")
        if self.anchor is None:
            if self.cursor is not None or type(self.stride) is not int or self.stride != 1 or type(self.distance) is not int or self.distance != 0:
                raise ValueError("An empty loop witness cannot retain progress")
            return
        if (type(self.anchor) is not str or len(self.anchor) != 64 or any(c not in "0123456789abcdef" for c in self.anchor)
                or type(self.cursor) is not str or not self.cursor
                or type(self.stride) is not int or self.stride < 1 or self.stride & (self.stride - 1)
                or type(self.distance) is not int or not 0 <= self.distance < self.stride):
            raise ValueError("Mandatory linked loop witness is malformed")

    def cleared(self) -> MandatoryLinkedLoopWatch:
        return MandatoryLinkedLoopWatch(schema_version=self.schema_version)

    def observe(self, signature: str, cursor: str, *,
                family: str = LINKED_EXILE_LOOP_FAMILY) -> tuple[MandatoryLinkedLoopWatch, bool]:
        """Brent's recurrence test uses one anchor regardless of cycle length."""
        if (
            type(family) is not str or family not in _FAMILIES
            or self.schema_version == 1 and family != LINKED_EXILE_LOOP_FAMILY
        ):
            raise ValueError("The loop witness does not support this proof family")
        stored_family = family if self.schema_version == 2 else None
        # The fast paths below return self without constructing a witness.
        # Validate every observation, including the closing edge of a cycle.
        candidate = MandatoryLinkedLoopWatch(signature, cursor, schema_version=self.schema_version,
                                             family=stored_family)
        if candidate.anchor is None:
            raise ValueError("A loop observation requires a position")
        if self.anchor is None or stored_family != self.family:
            return candidate, False
        if cursor == self.cursor:
            return self, False
        if signature == self.anchor:
            return self, True
        distance = self.distance + 1
        if distance == self.stride:
            return MandatoryLinkedLoopWatch(signature, cursor, self.stride * 2, 0,
                                            self.schema_version, stored_family), False
        return MandatoryLinkedLoopWatch(self.anchor, cursor, self.stride, distance,
                                        self.schema_version, stored_family), False

    def observe_trace(self, signature, cursor, *, family, trace: LoopTrace,
                      turn_order, active_player) -> tuple[MandatoryLinkedLoopWatch, LoopDecision | None]:
        """Classify only a fresh recurrence and discard proof on voluntary exits."""
        observed, repeated = self.observe(signature, cursor, family=family)
        if not repeated and not any(answer for _, answer in trace.unless_answers):
            return observed, None
        decision = trace.adjudicate(turn_order=turn_order, active_player=active_player)
        if not decision.draw:
            return observed.cleared(), decision
        return observed, decision


    def to_dict(self):
        value = {"schema_version": self.schema_version, "anchor": self.anchor, "cursor": self.cursor,
                 "stride": self.stride, "distance": self.distance}
        if self.schema_version == 2:
            value["family"] = self.family
        return value

    @classmethod
    def from_dict(cls, value):
        fields = {"schema_version", "anchor", "cursor", "stride", "distance"}
        if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int:
            raise ValueError("Unsupported mandatory loop witness schema")
        if value["schema_version"] == 2:
            fields.add("family")
        if set(value) != fields:
            raise ValueError("Unsupported mandatory loop witness schema")
        return cls(**value)
