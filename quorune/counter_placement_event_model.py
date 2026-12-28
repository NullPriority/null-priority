from __future__ import annotations

"""Closed identities and immutable committed counter occurrence facts."""

from collections.abc import Mapping
from dataclasses import dataclass
from .replacement.immutable import FrozenMap

COUNTER_PLACEMENT_EVENT='counter.put'
SINGLE_COUNTER_EVENT='counter.single_put'
COUNTER_EVENT_CAPABILITY='trigger.event.normalized_counter_placement'
COUNTER_EVENT_MECHANIC='trigger-event-normalized-counter-placement'


PROLIFERATE_ORDER_VERSION_FIELD = "proliferate_order_version"


def has_canonical_proliferate_choice_order(effect):
    if PROLIFERATE_ORDER_VERSION_FIELD not in effect:
        return False
    version = effect[PROLIFERATE_ORDER_VERSION_FIELD]
    if (
        type(version) is not int or version != 1
        or set(effect) != {"op", PROLIFERATE_ORDER_VERSION_FIELD}
        or effect["op"] != "proliferate"
    ):
        raise ValueError("Canonical proliferate requires its closed version-one ordering field")
    return True


def counter_placement_condition_names_kind(condition):
    if not isinstance(condition, Mapping):
        return False
    if set(condition) == {"field", "op", "value"}:
        return (condition["field"] == "counter" and condition["op"] == "eq"
                and type(condition["value"]) is str and bool(condition["value"]))
    clauses = condition.get("all")
    return isinstance(clauses, (list, tuple)) and any(map(counter_placement_condition_names_kind, clauses))


def counter_placement_event_dependencies(program, subscriptions):
    if uses_placement_copy(program):
        return placement_copy_dependencies(program)
    events = (program.event, *(child.event for child in subscriptions.subscriptions)) if subscriptions else (program.event,)
    normalized = {event.removesuffix(".self") for event in events}
    if not normalized.intersection({COUNTER_PLACEMENT_EVENT, SINGLE_COUNTER_EVENT}):
        return ()
    if normalized != {COUNTER_PLACEMENT_EVENT} or not counter_placement_condition_names_kind(program.event_condition):
        from .scalar_effect_amount_model import ScalarAmountOrigin, scalar_amount_specs

        if any(spec.origin is ScalarAmountOrigin.EVENT_AMOUNT for spec in scalar_amount_specs(program.effects)):
            raise ValueError("Counter amounts require a grouped placement event with a named counter kind")
    return (COUNTER_EVENT_CAPABILITY,)


def counter_quantity_provenance_version(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Unsupported counter quantity provenance version")
    return value


@dataclass(frozen=True,slots=True)
class CounterPlacementOccurrence:
    context: FrozenMap

    def __post_init__(self):
        object.__setattr__(self,'context',FrozenMap(self.context))
        value=self.context
        if type(value.get('amount')) is not int or value['amount']<=0 or type(value.get('counter')) is not str or not value['counter']:
            raise ValueError('Counter placement occurrence requires a positive actual quantity')
        if any(type(value.get(field)) is not str or not value[field] for field in ('card','card_object_identity','event_id','placing_player','controller','owner')):
            raise ValueError('Counter placement occurrence identity is unavailable')



PLACEMENT_COPY_CAPABILITY = "trigger.counters.copy_non_kree_creature_counters_optional"
PLACEMENT_COPY_FIELD = "copy_committed_counters"
PLACEMENT_COPY_TEMPLATE = "fixed-counter-placement-copy-v1"
PLACEMENT_COPY_DEPENDENCIES = (
    PLACEMENT_COPY_CAPABILITY, COUNTER_EVENT_CAPABILITY, "trigger.placement.apnap",
    "counter.producer.optional_fixed_event_trigger", "counter.producer.fixed_multikind_effect",
    "counter.placement.quantity_replacement",
)


def placement_copy_condition(excluded_subtype):
    return {"all": [
        {"field": "placing_player", "op": "eq", "value": "$source.controller"},
        {"field": "counter_kind_index", "op": "eq", "value": 1},
        {"field": "card", "op": "ne", "value": "$source.ref"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"not": {"field": "subtypes", "op": "contains_any", "value": [excluded_subtype]}},
        {"field": "amount", "op": "gte", "value": 1},
    ]}


def placement_copy_batch(excluded_subtype):
    return {"op": "place_counter_batch", "card": "$source.zone_object", "source": "$source",
            PLACEMENT_COPY_FIELD: {"version": 1, "excluded_subtype": excluded_subtype}}


def uses_placement_copy(program):
    return PLACEMENT_COPY_CAPABILITY in program.capability_dependencies or any(
        isinstance(e.get("effect"), Mapping) and PLACEMENT_COPY_FIELD in e["effect"]
        for e in program.effects
    )


def placement_copy_subtype(wrapper):
    batch = wrapper.get("effect")
    marker = batch.get(PLACEMENT_COPY_FIELD) if isinstance(batch, Mapping) else None
    if not isinstance(marker, Mapping):
        return None
    subtype = marker.get("excluded_subtype")
    # The existing capability is scoped to this subtype.
    expected = {"op": "offer_optional_counter_placement", "player": "$controller",
                "effect": placement_copy_batch(subtype)}
    if subtype != "kree" or type(marker.get("version")) is not int or FrozenMap(wrapper) != FrozenMap(expected):
        return None
    return subtype


def placement_copy_dependencies(program):
    from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    from .replacement.immutable import immutable_fingerprint

    subtype = placement_copy_subtype(program.effects[0]) if len(program.effects) == 1 else None
    if (not subtype or program.event != COUNTER_PLACEMENT_EVENT or program.active_zone != "battlefield"
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
            or immutable_fingerprint(program.event_condition or {}) != immutable_fingerprint(
                placement_copy_condition(subtype))):
        raise ValueError("A placement copy requires one matching another-creature occurrence")
    return PLACEMENT_COPY_DEPENDENCIES
