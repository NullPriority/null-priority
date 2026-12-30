"""Checked intervening conditions for creature arrival and self-entry subscriptions."""

from .context import PackError


def _creature_presence(condition):
    from .triggers import _fixed_public_condition, _lower_creature_power_exists

    spec = _fixed_public_condition(condition)
    if spec is None:
        return None
    return _lower_creature_power_exists(spec, strict=True)


def _state_qualified_dies(ability):
    """Exact controlled equipped-creature death trigger with versioned state check."""
    from .triggers import _CONTROLLER, _all_exact, _conjuncts, _subscription

    if ability.event != "creature.dies":
        return None
    clauses = _conjuncts(ability.event_condition)
    expected = (
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        _CONTROLLER,
        {"field": "permanent_state_version", "op": "eq", "value": 1},
        {"field": "permanent_state_equipped", "op": "eq", "value": True},
    )
    if not _all_exact(clauses, expected):
        return None
    return _subscription("battlefield", {
        "kind": "zone",
        "transition": "dies",
        "subject": "any",
        "predicate": {
            "zones": ["battlefield"],
            "controller": "context_controller",
            "types_all": ["creature"],
        },
        "equipped": True,
    })


def lower(ability):
    """Keep the actual entry event distinct from a condition checked again on resolution."""
    from .triggers import _CONTROLLER, _all_exact, _conjuncts, _eligible_shell, _subscription

    if not _eligible_shell(ability, allow_batch=False):
        return None
    if "intervening_condition" not in ability.coverage:
        return _state_qualified_dies(ability)
    if "fixed-entrant-name-absence" in ability.coverage:
        expected = (
            _CONTROLLER,
            {"field": "token", "op": "eq", "value": False},
            {"field": "entrant_name_absence", "op": "eq", "value": True},
        )
        if ability.event != "creature.enter" or not _all_exact(_conjuncts(ability.event_condition), expected):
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
