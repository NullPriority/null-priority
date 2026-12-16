"""Ordered destruction and named counter cleanup."""

from ..affected_permanents import AffectedPermanentSetSpec
from ..object_predicate import CounterAbsenceSpec, ObjectQuerySpec, PermanentStatePredicateSpec
from ..replacement.immutable import thaw_value

FIELD = "all_permanents_named_version"
TEXT = ("Destroy each nonland permanent without a fate counter on it, "
        "then remove all fate counters from all permanents.")
DEPENDENCIES = ("permanent.destroy.fixed_set", "state_query.permanent.counter_absence",
                "counter.removal.all_effect", "counter.removal.after_filtered_destruction")


def effects():
    query = ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",),
                            state_predicate=PermanentStatePredicateSpec(
                                counter_absence=CounterAbsenceSpec("fate")))
    return ({"op": "destroy_all", "source": "$source",
             "set": AffectedPermanentSetSpec(query).to_dict()},
            {"op": "remove_all_counters", "source": "$source", FIELD: 1, "counter": "fate"})


def validate_pair(rows, schema):
    if (schema is not None or len(rows) != 2 or type(rows[1].get(FIELD)) is not int
            or tuple(thaw_value(row) for row in rows) != effects()):
        raise ValueError("Expected ordered nonland destruction and named cleanup")
    return DEPENDENCIES


def price_matches(cost):
    from ..compiler.activated_costs import _TAP_ONLY_COST
    from ..util import stable_json
    expected = {**_TAP_ONLY_COST, "text": "{5}, {T}, Sacrifice this artifact",
                "mana": {**_TAP_ONLY_COST["mana"], "GENERIC": 5}, "sacrifice_source": True}
    return stable_json(thaw_value(cost)) == stable_json(expected)
