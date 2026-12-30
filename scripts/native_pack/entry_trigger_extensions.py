"""Checked intervening conditions for creature arrival and self-entry subscriptions."""

from .context import PackError
from .predicates import lower_object_predicate


def _creature_presence(condition):
    if (not isinstance(condition, dict)
            or set(condition) != {"field", "op", "value", "condition"}
            or condition["field"] != "fixed_public_state_condition"
            or condition["op"] != "truthy" or condition["value"] is not True):
        return None
    spec = condition["condition"]
    if (not isinstance(spec, dict)
            or set(spec) != {"kind", "amount", "counter_name", "predicate", "quantity", "schema_version"}
            or spec["kind"] != "controller_creature_numeric_exists"
            or type(spec["schema_version"]) is not int or spec["schema_version"] != 5
            or any(spec[key] is not None for key in ("amount", "counter_name", "quantity"))):
        return None
    predicate = lower_object_predicate(
        spec["predicate"], zones=["battlefield"], controller="context_controller",
    )
    power = predicate["power"]
    if (predicate["types_all"] != ["creature"] or predicate["types_any"]
            or predicate["subtypes_any"] or predicate["colors_all"]
            or predicate["legendary"] is not None or predicate["exclude_source"]
            or not isinstance(power, dict) or set(power) != {"at_least"}):
        return None
    return {
        "kind": "battlefield_count_at_least", "minimum": 1,
        "quantity": {"domain": "battlefield", "predicate": predicate, "reduction": "count"},
    }


def lower(ability):
    """Keep the actual entry event distinct from a condition checked again on resolution."""
    from .triggers import _subscription

    if (ability.active_zone != "battlefield" or ability.target_schema is not None
            or ability.trigger_limit is not None or "intervening_condition" not in ability.coverage
            or "one_or_more_event_batch" in ability.coverage):
        return None
    if "fixed-entrant-name-absence" in ability.coverage:
        condition = ability.event_condition
        expected = {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "token", "op": "eq", "value": False},
            {"field": "entrant_name_absence", "op": "eq", "value": True},
        ]}
        if (ability.event != "creature.enter" or condition != expected
                or condition["all"][1]["value"] is not False
                or condition["all"][2]["value"] is not True):
            raise PackError("entrant-name condition requires the exact nontoken creature entry")
        return _subscription("battlefield", {
            "kind": "zone", "transition": "enter", "subject": "any", "token": False,
            "predicate": {"zones": ["battlefield"], "controller": "context_controller",
                          "types_all": ["creature"]},
        }, intervening={"kind": "entrant_name_absent"})
    if (ability.event == "permanent.enter.self"
            and "fixed_public_state_intervening_condition" in ability.coverage):
        guard = _creature_presence(ability.event_condition)
        if guard is not None:
            return _subscription("battlefield", {
                "kind": "zone", "transition": "enter", "subject": "source",
                "predicate": {"zones": ["battlefield"]},
            }, intervening=guard)
    return None
