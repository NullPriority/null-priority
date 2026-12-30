"""Lower the closed event subscription shell of a trusted V2 ability.

The common exporter verifies trust and orders occurrence-bound instructions.
This module only recognizes conditions the native event owner can evaluate.
"""

from .context import CARD_TYPES


_CONTROLLER = {"field": "controller", "op": "eq", "value": "$source.controller"}
_SOURCE_OBJECT = {"field": "card", "op": "eq", "value": "$source.ref"}


def _conjuncts(condition):
    if isinstance(condition, dict) and set(condition) == {"all"}:
        children = condition["all"]
        if isinstance(children, list) and children and all(isinstance(node, dict) for node in children):
            return children
        return ()
    return (condition,) if isinstance(condition, dict) else ()


def _controller_conjuncts(condition):
    """Require exactly one positive same-controller conjunct."""
    clauses = _conjuncts(condition)
    if sum(clause == _CONTROLLER for clause in clauses) != 1:
        return None
    return [clause for clause in clauses if clause != _CONTROLLER]


def _atom(node, field, operator):
    return (
        isinstance(node, dict)
        and set(node) == {"field", "op", "value"}
        and node["field"] == field
        and node["op"] == operator
    )


def _union(node, fields):
    """Lower one homogeneous union of atoms, preserving the typed dimension."""
    if isinstance(node, dict) and set(node) == {"any"}:
        members = node["any"]
        if not isinstance(members, list) or not members:
            return None
    else:
        members = [node]

    selected = set()
    values = set()
    for member in members:
        field = member.get("field") if isinstance(member, dict) else None
        if not isinstance(field, str) or field not in fields or not _atom(member, field, "contains_any"):
            return None
        terms = member["value"]
        if not isinstance(terms, list) or not terms:
            return None
        for term in terms:
            if not isinstance(term, str) or not term or term != term.strip().casefold():
                return None
            if field != "subtypes" and term not in CARD_TYPES:
                return None
            values.add(term)
        selected.add(field)
    if len(selected) != 1:
        return None
    return {fields[selected.pop()]: sorted(values)}


def _attack_predicate(clauses):
    """Check the exact declaration characteristic version and bounded threshold."""
    if len(clauses) != 3:
        return None
    version = next((node for node in clauses if _atom(node, "attacker_characteristics_version", "eq")), None)
    power = next((node for node in clauses if _atom(node, "attacker_characteristics_power", "lte")), None)
    if (
        version is None or type(version["value"]) is not int or version["value"] != 1
        or power is None or type(power["value"]) is not int
        or not -(2**31) <= power["value"] < 2**31
    ):
        return None
    rest = [node for node in clauses if node is not version and node is not power]
    if len(rest) != 1:
        return None
    predicate = _union(rest[0], {"attacker_characteristics_types": "types_any"})
    return None if predicate is None else {**predicate, "power": {"at_most": power["value"]}}


def _scoped(variant, predicate):
    zone = "stack" if variant == "spell_cast" else "battlefield"
    return {
        "kind": "triggered",
        "event": {variant: {"predicate": {
            "zones": [zone], "controller": "context_controller", **predicate,
        }}},
    }


def lower(context, ability):
    """Return the kind header for represented checked timing, or None."""
    del context
    if (
        ability.active_zone != "battlefield"
        or ability.handlers
        or ability.cost_schema is not None
        or (ability.target_schema is not None and ability.event != "permanent.enter.self")
        or ability.trigger_limit is not None
        or ability.destination is not None
        or not ability.effects
        or "current_ability_fragment_required" not in ability.coverage
    ):
        return None
    condition = ability.event_condition
    if ability.event == "permanent.enter.self" and condition is None:
        return {"kind": "triggered", "event": "self_entered_battlefield"}
    if ability.event == "creature.attacks" and condition == _SOURCE_OBJECT:
        return {"kind": "triggered", "event": "self_attacked"}

    clauses = _controller_conjuncts(condition)
    if clauses is None:
        return None
    if ability.event == "land.enter" and not clauses:
        return _scoped("entered_battlefield", {"types_all": ["land"]})
    if ability.event == "spell.cast" and len(clauses) == 1:
        predicate = _union(clauses[0], {"types": "types_any", "subtypes": "subtypes_any"})
        return None if predicate is None else _scoped("spell_cast", predicate)
    if ability.event == "creature.attacks":
        predicate = _attack_predicate(clauses)
        return None if predicate is None else _scoped("attacked", predicate)
    return None
