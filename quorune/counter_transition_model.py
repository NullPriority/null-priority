"""Capture and group actual committed counter placements without revisiting state."""

from dataclasses import dataclass

from .counter_names import normalized_counter_name
from .counter_placement_event_model import CounterPlacementOccurrence
from .replacement.immutable import FrozenMap


COUNTER_TRANSITION_EVENT = "counter.committed_transition.v1"
COUNTER_TRANSITION_CAPABILITY = "trigger.event.committed_counter_placement_transition"


def counter_transitions_enabled(host):
    from .rules.event_subscriptions import event_has_capability_subscriber

    return (
        getattr(host.state, "counter_quantity_provenance_version", None) == 1
        and event_has_capability_subscriber(host, COUNTER_TRANSITION_EVENT, COUNTER_TRANSITION_CAPABILITY)
    )


@dataclass(frozen=True, slots=True)
class CommittedCounterTransition:
    object_id: str
    ref: str
    incarnation: str
    controller: str
    owner: str
    counter_name: str
    event_id: str
    before: int
    after: int

    def __post_init__(self):
        fields = (self.object_id, self.ref, self.incarnation, self.controller, self.owner, self.event_id)
        if (any(type(value) is not str or not value for value in fields)
                or type(self.counter_name) is not str or not self.counter_name
                or normalized_counter_name(self.counter_name) != self.counter_name
                or type(self.before) is not int or type(self.after) is not int
                or not 0 <= self.before < self.after):
            raise ValueError("A committed counter transition requires exact public identity and positive quantities")


def committed_counter_transition(host, row, transition):
    if row.subject_kind != "permanent" or row.amount <= 0 or row.event.payload.get("target_zone") != "battlefield":
        return None
    card = host.state.cards.get(row.subject_id)
    expected = row.event.payload.get("target_logical_object_id")
    if (card is None or card.zone != "battlefield" or expected is not None and expected != card.logical_object_id
            or transition.after - transition.before != row.amount):
        raise ValueError("The actual counter placement lost its committed incarnation or quantity")
    return CommittedCounterTransition(
        card.object_id, card.ref, card.logical_object_id, card.controller, card.owner,
        row.counter_name, row.event.event_id, transition.before, transition.after,
    )


@dataclass(frozen=True, slots=True)
class CounterTransitionOccurrence(CounterPlacementOccurrence):
    def __post_init__(self):
        object.__setattr__(self, "context", FrozenMap(self.context))
        value = self.context
        required = {"card", "card_object_identity", "controller", "owner", "counter", "before", "after",
                    "amount", "counter_event_ids", "event_id"}
        identifiers = value.get("counter_event_ids")
        if (set(value) != required
                or any(type(value[key]) is not str or not value[key]
                       for key in ("card", "card_object_identity", "controller", "owner", "counter"))
                or normalized_counter_name(value["counter"]) != value["counter"]
                or type(value["before"]) is not int or type(value["after"]) is not int
                or not 0 <= value["before"] < value["after"]
                or type(value["amount"]) is not int or value["amount"] != value["after"] - value["before"]
                or not isinstance(identifiers, tuple) or not identifiers
                or any(type(event_id) is not str or not event_id for event_id in identifiers)
                or len(identifiers) != len(set(identifiers))
                or value["event_id"] != _occurrence_id(identifiers)):
            raise ValueError("Counter transitions require the exact grouped committed placement")


def _occurrence_id(events):
    return COUNTER_TRANSITION_EVENT + ":" + ":".join(events)


def group_counter_transitions(results):
    """Join all placement rows for one incarnation and counter kind, across placers."""
    groups = {}
    for result in results:
        row = result.committed_transition
        if row is None:
            continue
        key = row.object_id, row.incarnation, row.counter_name
        group = groups.setdefault(key, [])
        if group and group[-1].after != row.before:
            raise ValueError("A grouped counter transition requires contiguous committed placements")
        group.append(row)
    occurrences = []
    for group in groups.values():
        first, last = group[0], group[-1]
        identifiers = tuple(row.event_id for row in group)
        occurrences.append(CounterTransitionOccurrence(FrozenMap({
            "card": first.ref, "card_object_identity": first.incarnation,
            "controller": last.controller, "owner": first.owner, "counter": first.counter_name,
            "before": first.before, "after": last.after, "amount": last.after - first.before,
            "counter_event_ids": identifiers, "event_id": _occurrence_id(identifiers),
        })))
    return tuple(occurrences)
