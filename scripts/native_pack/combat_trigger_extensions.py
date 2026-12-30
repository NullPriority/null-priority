"""Narrow combat subscriptions for actual blocker pairs and player damage batches."""


def lower(ability):
    from .triggers import _subscription

    if (ability.active_zone != "battlefield" or ability.target_schema is not None
            or ability.trigger_limit is not None or "intervening_condition" in ability.coverage):
        return None
    condition = ability.event_condition
    aggregate = "one_or_more_event_batch" in ability.coverage
    if (ability.event == "creature.becomes_blocked_by" and not aggregate
            and condition == {
                "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card",
            }):
        return _subscription("battlefield", {"kind": "equipped_blocked_by_creature"})

    if (ability.event != "damage.dealt" or not aggregate or not isinstance(condition, dict)
            or set(condition) != {"all"}):
        return None
    terms = condition["all"]
    if (not isinstance(terms, list) or len(terms) != 6 or terms[:5] != [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_zone", "op": "eq", "value": "battlefield"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
    ] or terms[3]["value"] is not True):
        return None
    excluded = terms[-1]
    if not isinstance(excluded, dict) or set(excluded) != {"not"}:
        return None
    subtype = excluded["not"]
    if (not isinstance(subtype, dict) or set(subtype) != {"field", "op", "value"}
            or subtype["field"] != "source_subtypes" or subtype["op"] != "contains_any"
            or not isinstance(subtype["value"], list) or len(subtype["value"]) != 1):
        return None
    value = subtype["value"][0]
    if not isinstance(value, str) or not value.isascii() or not value.isalpha() or value != value.lower():
        return None
    return _subscription("battlefield", {
        "kind": "controlled_combat_damage_to_player", "excluded_subtype": value,
    }, aggregate=True)
