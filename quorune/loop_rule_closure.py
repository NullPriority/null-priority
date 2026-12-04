from __future__ import annotations

"""Conservative observer predicates for a proposed compiled loop domain.

This is an analysis primitive. It does not grant an action, mutate state, or
stand in for a full proof of replacement, characteristic, and event closure.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .ability_fragments import canonical_ability_fragments, granted_triggered_specs
from .discard_effect_origin import event_source_zone
from .rules.event_subscriptions import FixedEventSubscriptionSet
from .trigger_discovery import _event_programs_for_source, _selected_event_subscription


def fixed_loop_activation(program) -> bool:
    """Recognize an unselected activated ability with a fixed catalog price."""
    if program.event != "activate" or not program.handlers:
        return False
    for handler in program.handlers:
        kind = handler.get("handler_id")
        if kind == "activation.catalog.pinned.v1":
            ability = handler.get("ability", {})
        elif kind == "ability.activated.self-zone-move.v1":
            move = handler.get("move", {})
            if (move.get("origin"), move.get("destination")) != ("command", "battlefield"):
                return False
            ability = move.get("ability", {})
        else:
            return False
        if not ability or any(ability.get(key) for key in (
            "activation_conditions", "life_payment", "complex_symbols", "choices", "uncompiled_costs",
        )):
            return False
    return True


class Certainty(Enum):
    NO = 0
    YES = 1
    UNKNOWN = 2


@dataclass(frozen=True, slots=True)
class ClosedNumberRange:
    minimum: int
    maximum: int

    def __post_init__(self) -> None:
        if type(self.minimum) is not int or type(self.maximum) is not int or self.minimum > self.maximum:
            raise ValueError("An observer range requires bounded integer endpoints.")


@dataclass(frozen=True, slots=True)
class ImmutableSourceFacts:
    ref: str
    controller: str
    owner: str
    object_id: str

    def resolve(self, value: Any) -> Any:
        if isinstance(value, str) and value.startswith("$"):
            return {
                "$source.ref": self.ref,
                "$source.controller": self.controller,
                "$source.owner": self.owner,
                "$source.object_id": self.object_id,
            }.get(value, Certainty.UNKNOWN)
        if isinstance(value, (list, tuple)):
            resolved = tuple(self.resolve(item) for item in value)
            return Certainty.UNKNOWN if Certainty.UNKNOWN in resolved else resolved
        return value


@dataclass(frozen=True, slots=True)
class LoopOccurrenceDomain:
    event: str
    known: Mapping[str, Any]
    ranges: Mapping[str, ClosedNumberRange]

    def field(self, name: str) -> Any:
        if name in self.known:
            return self.known[name]
        return self.ranges.get(name, Certainty.UNKNOWN)


def _number_comparison(actual: ClosedNumberRange, op: str, desired: int) -> Certainty:
    low, high = actual.minimum, actual.maximum
    if op == "eq":
        if not low <= desired <= high:
            return Certainty.NO
        if low == high == desired:
            return Certainty.YES
    elif op == "gt":
        if low > desired:
            return Certainty.YES
        if high <= desired:
            return Certainty.NO
    elif op == "gte":
        if low >= desired:
            return Certainty.YES
        if high < desired:
            return Certainty.NO
    elif op == "lt":
        if high < desired:
            return Certainty.YES
        if low >= desired:
            return Certainty.NO
    elif op == "lte":
        if high <= desired:
            return Certainty.YES
        if low > desired:
            return Certainty.NO
    return Certainty.UNKNOWN


def _not(value: Certainty) -> Certainty:
    return (
        Certainty.UNKNOWN if value is Certainty.UNKNOWN
        else Certainty.NO if value is Certainty.YES else Certainty.YES
    )


def _group(
    op: str, terms: Any, occurrence: LoopOccurrenceDomain, source: ImmutableSourceFacts,
) -> Certainty:
    if not isinstance(terms, Sequence) or isinstance(terms, (str, bytes)) or not terms:
        return Certainty.UNKNOWN
    terminal = Certainty.NO if op == "all" else Certainty.YES
    for term in terms:
        result = evaluate_condition(term, occurrence, source)
        # Preserve native left-to-right short circuiting. An unknown term
        # might fail its own authority check before a later known term.
        if result in (terminal, Certainty.UNKNOWN):
            return result
    return _not(terminal)


def evaluate_condition(
    condition: Any, occurrence: LoopOccurrenceDomain, source: ImmutableSourceFacts,
) -> Certainty:
    """Prove a predicate result over a defined interval, or explicitly abstain."""
    if condition is None:
        return Certainty.YES
    if not isinstance(condition, Mapping):
        return Certainty.UNKNOWN
    if set(condition) == {"all"}:
        return _group("all", condition["all"], occurrence, source)
    if set(condition) == {"any"}:
        return _group("any", condition["any"], occurrence, source)
    if set(condition) == {"not"}:
        return _not(evaluate_condition(condition["not"], occurrence, source))
    if set(condition) != {"field", "op", "value"} or not isinstance(condition["field"], str):
        return Certainty.UNKNOWN
    op = condition["op"]
    actual = occurrence.field(condition["field"])
    desired = source.resolve(condition["value"])
    if actual is Certainty.UNKNOWN or desired is Certainty.UNKNOWN:
        return Certainty.UNKNOWN
    if isinstance(actual, ClosedNumberRange):
        if type(desired) is not int:
            return Certainty.UNKNOWN
        return _number_comparison(actual, op, desired)
    if op == "eq" and type(actual) in {str, bool, int, type(None)} and type(desired) in {str, bool, int, type(None)}:
        return Certainty.YES if actual == desired else Certainty.NO
    if op in {"truthy", "falsy"} and type(actual) in {bool, int, type(None)}:
        truth = bool(actual)
        return Certainty.YES if truth == (op == "truthy") else Certainty.NO
    if op == "contains_any" and isinstance(actual, (tuple, list)) and isinstance(desired, (tuple, list)):
        if any(type(value) is not str for value in (*actual, *desired)):
            return Certainty.UNKNOWN
        return Certainty.YES if set(actual).intersection(desired) else Certainty.NO
    if type(actual) is int and type(desired) is int:
        return _number_comparison(ClosedNumberRange(actual, actual), op, desired)
    return Certainty.UNKNOWN


def observer_may_run(
    program: Any, source: ImmutableSourceFacts, source_zone: str, occurrence: LoopOccurrenceDomain,
) -> bool:
    """Prove an observer cannot match. Never skip an unknown observer shape."""
    try:
        selected = _selected_event_subscription(program, occurrence.event)
    except (AttributeError, TypeError, ValueError):
        return True
    return _observer_may_run_selected(program, source, source_zone, occurrence, selected)


def _observer_may_run_selected(program, source, source_zone, occurrence, selected):
    matches, self_event, condition = selected
    try:
        if not matches or program.active_zone != event_source_zone(occurrence.event, source_zone):
            return False
    except (AttributeError, TypeError, ValueError):
        return True
    if self_event:
        subject = occurrence.field("card")
        if isinstance(subject, str) and subject != source.ref:
            return False
    if condition is None:
        # Native unqualified event subscriptions have event-specific default
        # rules. Retaining all of them here is conservative.
        return True
    return evaluate_condition(condition, occurrence, source) is not Certainty.NO


def possible_observer_events(
    program: Any, source: ImmutableSourceFacts, source_zone: str,
    domains: tuple[LoopOccurrenceDomain, ...],
) -> tuple[str, ...]:
    """Decode one candidate's subscriptions once for a proposed loop segment."""
    try:
        decoded = FixedEventSubscriptionSet.from_condition(program.event_condition)
        if decoded is None and type(program.event) is not str:
            raise TypeError("Unrepresented observer event")
        declared = ({program.event.removesuffix(".self")} if decoded is None else
                    {entry.event.removesuffix(".self") for entry in decoded.subscriptions})
    except (AttributeError, TypeError, ValueError):
        return tuple(domain.event for domain in domains if observer_may_run(program, source, source_zone, domain))
    conditions = {}
    events = []
    for domain in domains:
        if domain.event not in declared:
            continue
        if domain.event not in conditions:
            conditions[domain.event] = _selected_event_subscription(program, domain.event, decoded=decoded)
        if _observer_may_run_selected(program, source, source_zone, domain, conditions[domain.event]):
            events.append(domain.event)
    return tuple(events)


def compile_snapshot_observers(
    host: Any, source: Any, events: tuple[str, ...], *,
    characteristics: Mapping[str, Any] | None = None,
    fragments: tuple[Any, ...] | None = None,
) -> tuple[tuple[str, Any], ...]:
    """Prepare only distinct printed/copied zone lookups and actual grant events.

    The caller holds one immutable read frame. The result has no authority over
    future board states; later variant checks still need to establish closure.
    """
    if not events:
        return ()
    if characteristics is None:
        characteristics = host._effective_card_data(source)
    if fragments is None:
        fragments = canonical_ability_fragments(characteristics.get("ability_fragments", ()))
    zones: dict[str, str] = {}
    for event in events:
        zones.setdefault(event_source_zone(event, source.zone), event)
    needed = dict.fromkeys(zones.values())
    for descriptor in granted_triggered_specs(fragments):
        event = descriptor.event.removesuffix(".self")
        if event in events:
            needed[event] = None

    compiled = {}
    source_views = {source.object_id: characteristics}
    for event in needed:
        zone, _, programs = _event_programs_for_source(
            host, source, event, source_zones=None,
            source_characteristics=source_views,
        )
        for program, _ in programs:
            compiled.setdefault((zone, id(program)), (zone, program))
    return tuple(compiled.values())
