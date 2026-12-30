"""Lower the closed event subscription shell of a trusted V2 ability.

The common exporter verifies trust and orders occurrence-bound instructions.
This module only recognizes conditions the native event owner can evaluate.
"""

from . import combat_trigger_extensions, entry_trigger_extensions
from .context import CARD_TYPES


_CONTROLLER = {"field": "controller", "op": "eq", "value": "$source.controller"}
_SOURCE_OBJECT = {"field": "card", "op": "eq", "value": "$source.ref"}
_QUERY_CONDITION_KEYS = frozenset({
    "kind", "amount", "counter_name", "predicate", "quantity", "schema_version",
})
_PUBLIC_FACT_CONDITION_KEYS = _QUERY_CONDITION_KEYS | {"fact", "fact_parameter"}


def _exact_value(actual, expected):
    if isinstance(expected, (bool, int)):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and set(actual) == set(expected)
            and all(_exact_value(actual[key], val) for key, val in expected.items())
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_exact_value(left, right) for left, right in zip(actual, expected))
        )
    return actual == expected


def _exact_clause(clause, target):
    return _exact_value(clause, target)


def _all_exact(clauses, expected):
    """Match ``clauses`` one-to-one against ``expected`` with strict bool/int typing."""
    if (
        not isinstance(clauses, list)
        or len(clauses) != len(expected)
        or any(not isinstance(clause, dict) for clause in clauses)
    ):
        return False
    used = set()
    for target in expected:
        matched = next(
            (idx for idx, clause in enumerate(clauses)
             if idx not in used and _exact_clause(clause, target)),
            None,
        )
        if matched is None:
            return False
        used.add(matched)
    return True


def _eligible_shell(
    ability,
    *,
    zones=("battlefield",),
    allow_effects=True,
    allow_targets=False,
    allow_limit=False,
    allow_batch=True,
    allow_intervening=True,
    require_fragment=False,
):
    return (
        ability.active_zone in zones
        and not ability.handlers
        and ability.cost_schema is None
        and ability.destination is None
        and (bool(ability.effects) if allow_effects else not ability.effects)
        and (allow_targets or ability.target_schema is None)
        and (allow_limit or ability.trigger_limit is None)
        and (allow_batch or "one_or_more_event_batch" not in ability.coverage)
        and (allow_intervening or "intervening_condition" not in ability.coverage)
        and (not require_fragment or "current_ability_fragment_required" in ability.coverage)
    )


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
    if sum(_exact_clause(clause, _CONTROLLER) for clause in clauses) != 1:
        return None
    return [clause for clause in clauses if not _exact_clause(clause, _CONTROLLER)]


def _atom(node, field, operator):
    return (
        isinstance(node, dict)
        and set(node) == {"field", "op", "value"}
        and node["field"] == field
        and node["op"] == operator
    )


def _fixed_public_condition(node, *, keys=_QUERY_CONDITION_KEYS):
    if (
        not isinstance(node, dict)
        or set(node) != {"field", "op", "value", "condition"}
        or node["field"] != "fixed_public_state_condition"
        or node["op"] != "truthy"
        or node["value"] is not True
    ):
        return None
    raw = node["condition"]
    if (
        not isinstance(raw, dict)
        or set(raw) != keys
        or raw["counter_name"] is not None
        or type(raw["schema_version"]) is not int
    ):
        return None
    return raw


def _lower_creature_power_exists(raw, *, strict=False):
    if (
        raw["kind"] != "controller_creature_numeric_exists"
        or raw["schema_version"] != 5
        or raw["quantity"] is not None
        or raw["amount"] is not None
    ):
        return None
    from .predicates import lower_object_predicate

    predicate = lower_object_predicate(
        raw["predicate"], zones=["battlefield"], controller="context_controller",
    )
    power = predicate["power"]
    if strict:
        if (
            predicate["types_all"] != ["creature"]
            or predicate["types_any"]
            or predicate["subtypes_any"]
            or predicate["colors_all"]
            or predicate["legendary"] is not None
            or predicate["exclude_source"]
            or not isinstance(power, dict)
            or set(power) != {"at_least"}
        ):
            return None
    elif "creature" not in predicate["types_all"] or power is None:
        return None
    return {
        "kind": "battlefield_count_at_least",
        "minimum": 1,
        "quantity": {"domain": "battlefield", "predicate": predicate, "reduction": "count"},
    }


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


def _bounded(value, *, signed=False):
    return type(value) is int and (-(2**31) if signed else 0) <= value < 2**31


def _step_relation(condition):
    steps = {
        step: step for step in (
            "untap", "upkeep", "draw", "precombat_main", "beginning_combat",
            "declare_attackers", "declare_blockers", "combat_damage", "end_combat",
            "postcombat_main", "cleanup",
        )
    }
    steps["end_step"] = "end"
    clauses = _conjuncts(condition)
    if len(clauses) not in {1, 2}:
        return None
    captured = None
    relation = {"kind": "controller", "relation": "any"} if len(clauses) == 1 else None
    for clause in clauses:
        if (
            captured is None and _atom(clause, "step", "eq")
            and isinstance(clause["value"], str) and clause["value"] in steps
        ):
            captured = steps[clause["value"]]
        elif relation is None:
            if _atom(clause, "player", "eq") and clause["value"] == "$source.owner":
                relation = {"kind": "owner"}
            elif _atom(clause, "player", "eq") and clause["value"] == "$source.controller":
                relation = {"kind": "controller", "relation": "controller"}
            elif _atom(clause, "player", "ne") and clause["value"] == "$source.controller":
                relation = {"kind": "controller", "relation": "opponent"}
            else:
                return None
        else:
            return None
    return (relation, captured) if relation is not None and captured is not None else None


def _intervening_step(condition):
    clauses = _conjuncts(condition)
    if len(clauses) != 2:
        return None
    semantic = next((clause for clause in clauses
                     if clause.get("field") == "fixed_public_state_condition"), None)
    raw = _fixed_public_condition(semantic)
    if raw is None:
        return None
    original = next(clause for clause in clauses if clause is not semantic)
    stage = _step_relation(original)
    if stage is None:
        return None
    if (
        raw["kind"] == "query_count_at_most" and raw["schema_version"] == 2
        and raw["predicate"] is None and _bounded(raw["amount"])
    ):
        from .quantities import lower_public_query
        quantity = lower_public_query(raw["quantity"])
        if quantity["domain"] == "battlefield":
            return stage, {"kind": "battlefield_count_at_most", "quantity": quantity, "maximum": raw["amount"]}
    guard = _lower_creature_power_exists(raw)
    return (stage, guard) if guard is not None else None


def _subscription(source, timing, *, aggregate=False, limit=None, intervening=None):
    data = {"source": source, "timing": timing, "cardinality": "one_or_more" if aggregate else "each_member"}
    if limit is not None:
        data["limit"] = limit
    if intervening is not None:
        data["intervening"] = intervening
    return {"kind": "triggered", "event": {"subscription": data}}


_OWNED_COMMANDER_ENTERED = {"field": "owned_commander_entered", "op": "truthy", "value": True}
_OWNED_COMMANDER_ATTACKED = {"field": "owned_commander_declared_attack", "op": "truthy", "value": True}


def _multi_event_timing(event, condition):
    if event == "permanent.enter":
        if _exact_clause(condition, _SOURCE_OBJECT):
            return "enter", {
                "kind": "zone", "transition": "enter", "subject": "source",
                "predicate": {"zones": ["battlefield"]}, "token": None,
            }
        if _exact_clause(condition, _OWNED_COMMANDER_ENTERED):
            return "enter", {
                "kind": "zone", "transition": "enter", "subject": "owned_commander",
                "predicate": {"zones": ["battlefield"]}, "token": None,
            }
    elif event == "creature.dies" and _exact_clause(condition, _SOURCE_OBJECT):
        return "depart", {
            "kind": "zone", "transition": "dies", "subject": "source",
            "predicate": {"zones": ["battlefield"]}, "token": None,
        }
    elif event == "creature.blocks" and _exact_clause(condition, _SOURCE_OBJECT):
        return "block", {"kind": "block", "subject": "source"}
    elif event == "creature.attacks":
        if _exact_clause(condition, _SOURCE_OBJECT):
            return "attack", {"kind": "attack", "subject": "source"}
        if _exact_clause(condition, _OWNED_COMMANDER_ATTACKED):
            return "attack", {"kind": "attack", "subject": "owned_commander"}
    return None


def _v5_multi_event(ability):
    condition = ability.event_condition
    if not isinstance(condition, dict) or set(condition) != {"event_subscriptions"}:
        return None
    entries = condition["event_subscriptions"]
    if (not isinstance(entries, list) or len(entries) < 2
            or "fixed_multi_event_subscription" not in ability.coverage
            or ability.trigger_limit is not None):
        return None
    subscriptions = []
    stages = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"event", "condition"}:
            return None
        mapped = _multi_event_timing(entry["event"], entry["condition"])
        if mapped is None:
            return None
        stage, timing = mapped
        if stage in stages:
            return None
        stages.add(stage)
        subscriptions.append(_subscription("battlefield", timing)["event"]["subscription"])
    return {"kind": "triggered", "event": {"subscriptions": subscriptions}}


def soulbond_role(kind):
    if not isinstance(kind, dict) or kind.get("kind") != "triggered":
        return None
    event = kind.get("event")
    if not isinstance(event, dict) or set(event) != {"subscription"}:
        return None
    subscription = event["subscription"]
    if not isinstance(subscription, dict):
        return None
    condition = subscription.get("intervening")
    if condition == {"kind": "soulbond_own_entry"}:
        return "own_entry"
    if condition == {"kind": "soulbond_other_entry"}:
        return "other_entry"
    return None


def _soulbond_timing(ability):
    from quorune.soulbond_model import (
        SOULBOND_CHOICE_OPERATION, SOULBOND_COVERAGE, SOULBOND_OTHER_CONDITION, SOULBOND_SELF_CONDITION,
    )

    if (ability.active_zone != "battlefield" or ability.target_schema is not None
            or ability.trigger_limit is not None or SOULBOND_COVERAGE not in ability.coverage
            or "intervening_condition" not in ability.coverage or len(ability.effects) != 1):
        return None
    if ability.event == "permanent.enter.self":
        other = False
        expected = [{"field": SOULBOND_SELF_CONDITION, "op": "truthy"}]
    elif ability.event == "permanent.enter":
        other = True
        expected = [
            {"field": SOULBOND_OTHER_CONDITION, "op": "truthy"},
            {"field": "card", "op": "ne", "value": "$source.ref"},
            _CONTROLLER,
            {"field": "types", "op": "contains_any", "value": ["creature"]},
        ]
    else:
        return None
    if ability.event_condition != {"all": expected} or ability.effects[0] != {
        "op": SOULBOND_CHOICE_OPERATION, "player": "$controller", "source_ref": "$source",
        "source_identity": "$context.source_logical_object_id",
        "mode": "other_entry" if other else "source_entry",
        "entered_ref": "$context.card" if other else None,
        "entered_identity": "$context.card_object_identity" if other else None,
    }:
        return None
    return _subscription("battlefield", {
        "kind": "zone", "transition": "enter", "subject": "other" if other else "source",
        "predicate": {"zones": ["battlefield"], "types_all": ["creature"],
                      "controller": "context_controller" if other else "any"},
        "token": None,
    }, intervening={"kind": "soulbond_other_entry" if other else "soulbond_own_entry"})


def _v5_timing(ability, *, allow_modal=False):
    if (
        ability.active_zone != "battlefield"
        or (ability.target_schema is not None and not allow_modal)
        or ability.trigger_limit is not None
    ):
        return None
    if multi := _v5_multi_event(ability):
        return multi
    condition = ability.event_condition
    if ability.event == "permanent.enter.self":
        raw = _fixed_public_condition(condition, keys=_PUBLIC_FACT_CONDITION_KEYS)
        if raw is not None and _exact_value(raw, {
            "amount": 1, "counter_name": None, "fact": "opponent_has_greater_metric",
            "fact_parameter": "land_count", "kind": "public_fact_at_least",
            "predicate": None, "quantity": None, "schema_version": 4,
        }):
            return _subscription("battlefield", {
                "kind": "zone", "transition": "enter", "subject": "source",
                "predicate": {"zones": ["battlefield"]}, "token": None,
            }, intervening={"kind": "opponent_has_more_lands"})
        if _exact_clause(condition, {"field": "cast_option", "op": "eq", "value": "kicked"}):
            return _subscription("battlefield", {"kind": "kicked_entry"})
    if ability.event == "creature.attacks" and _exact_clause(condition, {
        "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card",
    }):
        return _subscription("battlefield", {"kind": "attack", "subject": "equipped_creature"})
    if ability.event == "damage.dealt":
        expected = (
            {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
        )
        if _all_exact(_conjuncts(condition), expected):
            return _subscription("battlefield", {"kind": "equipped_combat_damage_to_player"})
    if ability.event == "step.begin" and _exact_clause(condition, {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "source_echo_control_condition", "op": "truthy"},
    ]}):
        return _subscription("battlefield", {"kind": "echo"})
    return None

def _zone_subscription(ability):
    events = {
        "permanent.enter": ("enter", None, None),
        "creature.enter": ("enter", None, "creature"),
        "artifact.enter": ("enter", None, "artifact"),
        "creature.dies": ("dies", None, None),
        "creature.dies.self": ("dies", "source", None),
        "permanent.leave": ("leave", None, None),
        "permanent.leave.self": ("leave", "source", None),
    }
    if ability.active_zone != "battlefield" or ability.event not in events:
        return None
    transition, fixed_subject, required_type = events[ability.event]
    condition = ability.event_condition
    if fixed_subject is not None and condition is not None:
        return None
    if condition is not None and not _conjuncts(condition):
        return None
    timing = {"kind": "zone", "transition": transition, "subject": fixed_subject or "any"}
    predicate = {"zones": ["battlefield"]}
    if required_type is not None:
        predicate["types_all"] = [required_type]
    used = set()
    for clause in _conjuncts(condition):
        field = clause.get("field")
        if isinstance(field, str) and field in used:
            return None
        if clause == _CONTROLLER:
            predicate["controller"] = "context_controller"
        elif _atom(clause, "controller", "ne") and clause["value"] == "$source.controller":
            predicate["controller"] = "opponent"
        elif clause == _SOURCE_OBJECT:
            timing["subject"] = "source"
        elif _atom(clause, "card", "ne") and clause["value"] == "$source.ref":
            timing["subject"] = "other"
        elif _atom(clause, "token", "eq") and type(clause["value"]) is bool:
            timing["token"] = clause["value"]
        elif _atom(clause, "token", "truthy") and clause["value"] is True:
            timing["token"] = True
        elif _atom(clause, "token", "in") and (
            isinstance(clause["value"], list) and len(clause["value"]) == 2
            and all(type(value) is bool for value in clause["value"])
            and clause["value"][0] != clause["value"][1]
        ):
            # The canonical boolean union does not constrain this member.
            pass
        elif _atom(clause, "power", "gte") and _bounded(clause["value"], signed=True):
            predicate["power"] = {"at_least": clause["value"]}
        elif _atom(clause, "power", "lte") and _bounded(clause["value"], signed=True):
            predicate["power"] = {"at_most": clause["value"]}
        elif transition == "enter" and _atom(clause, "mana_value", "lte") and _bounded(clause["value"]):
            timing["mana_value_at_most"] = clause["value"]
        else:
            matches = _union(clause, {"types": "types_any", "subtypes": "subtypes_any"})
            if matches is None or predicate.keys() & matches.keys():
                return None
            predicate.update(matches)
        if isinstance(field, str):
            used.add(field)
    timing["predicate"] = predicate
    limit = ability.trigger_limit
    if limit is not None:
        version = limit.get("schema_version") if isinstance(limit, dict) else None
        if type(version) is not int:
            return None
        if transition == "enter" and limit == {"kind": "once_per_turn", "schema_version": 1}:
            limit = "once_per_turn_live_incarnation"
        elif transition in ("dies", "leave") and limit == {
            "kind": "once_per_turn", "schema_version": 2, "source_scope": "event_incarnation",
        }:
            limit = "once_per_turn_event_incarnation"
        else:
            return None
    return _subscription(
        ability.active_zone, timing,
        aggregate="one_or_more_event_batch" in ability.coverage, limit=limit,
    )


def _step_or_draw_subscription(ability):
    if ability.trigger_limit is not None or "one_or_more_event_batch" in ability.coverage:
        return None
    condition = ability.event_condition
    if ability.event == "step.begin":
        stage = _step_relation(condition)
        intervening = None
        if stage is None:
            guarded = _intervening_step(condition)
            if guarded is None:
                return None
            stage, intervening = guarded
        player, step = stage
        if ability.active_zone == "graveyard" and (player["kind"] != "owner" or step != "upkeep"):
            return None
        return _subscription(ability.active_zone, {
            "kind": "step", "step": step, "player": player,
        }, intervening=intervening)
    if ability.event not in {"card.drawn", "card.second_draw"} or ability.active_zone != "battlefield":
        return None
    relation = {"field": "player", "op": "eq", "value": "$source.controller"}
    clauses = _conjuncts(condition)
    if sum(clause == relation for clause in clauses) != 1:
        return None
    rest = [clause for clause in clauses if clause != relation]
    ordinal = 2 if ability.event == "card.second_draw" else None
    if rest:
        if ordinal is not None or len(rest) != 1 or not _atom(rest[0], "draw_ordinal", "eq"):
            return None
        ordinal = rest[0]["value"]
        if not _bounded(ordinal) or ordinal == 0:
            return None
    return _subscription(ability.active_zone, {"kind": "draw", "player": "controller", "ordinal": ordinal})


def _has_modal_body(ability, *, schema_version):
    return (
        schema_version >= 6
        and not ability.effects
        and isinstance(ability.target_schema, dict)
        and "modes" in ability.target_schema
    )


def lower(context, ability):
    """Return the kind header for represented checked timing, or None."""
    schema_version = context.schema_version if context is not None else 1
    extended = context is None or schema_version >= 3
    allow_modal = _has_modal_body(ability, schema_version=schema_version)
    if not _eligible_shell(
        ability,
        zones=("battlefield", "graveyard"),
        allow_effects=not allow_modal,
        allow_targets=True,
        allow_limit=True,
        require_fragment=True,
    ):
        return None
    condition = ability.event_condition
    if context is not None and context.schema_version >= 6:
        if timing := _soulbond_timing(ability) or entry_trigger_extensions.lower(ability):
            return timing
    if context is not None and context.schema_version >= 5:
        if timing := (
            combat_trigger_extensions.lower(ability, schema_version=context.schema_version)
            or _v5_timing(ability, allow_modal=allow_modal)
        ):
            return timing
    if extended:
        if header := _zone_subscription(ability) or _step_or_draw_subscription(ability):
            return header
    if (
        ability.active_zone != "battlefield"
        or (
            ability.target_schema is not None
            and not allow_modal
            and ability.event not in {"permanent.enter.self", "creature.attacks"}
        )
        or ability.trigger_limit is not None
        or "one_or_more_event_batch" in ability.coverage
    ):
        return None
    if ability.event == "permanent.enter.self" and condition is None:
        return {"kind": "triggered", "event": "self_entered_battlefield"}
    if ability.event == "creature.attacks" and condition == _SOURCE_OBJECT:
        return {"kind": "triggered", "event": "self_attacked"}

    clauses = _controller_conjuncts(condition)
    if clauses is None:
        return None
    if ability.event == "land.enter" and not clauses:
        return _scoped("entered_battlefield", {"types_all": ["land"]})
    if ability.event == "spell.cast":
        if not clauses:
            return _scoped("spell_cast", {})
        if len(clauses) == 1:
            clause = clauses[0]
            predicate = _union(clause, {"types": "types_any", "subtypes": "subtypes_any"})
            if (
                predicate is None and context is not None and context.schema_version >= 4
                and isinstance(clause, dict) and set(clause) == {"not"}
                and _atom(clause["not"], "types", "contains_any")
            ):
                predicate = _union(clause["not"], {"types": "types_none"})
            return None if predicate is None else _scoped("spell_cast", predicate)
        return None
    if ability.event == "creature.attacks":
        if extended and not clauses:
            return _scoped("attacked", {"types_all": ["creature"]})
        predicate = _attack_predicate(clauses)
        return None if predicate is None else _scoped("attacked", predicate)
    return None
