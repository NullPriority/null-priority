"""Lower only the named typed timing envelope, never an Oracle card name."""


def lower(context, ability):
    if (
        context.schema_version < 4
        or ability.event not in {"permanent.tap", "permanent.untap"}
        or ability.active_zone != "battlefield"
        or ability.handlers or ability.cost_schema is not None
        or ability.destination is not None or ability.trigger_limit is not None
        or not ability.effects
        or "current_ability_fragment_required" not in ability.coverage
        or "one_or_more_event_batch" in ability.coverage
        or ability.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
    ):
        return None
    subscription = {
        "source": "battlefield",
        "timing": {
            "kind": "tap", "subject": "source", "predicate": {"zones": ["battlefield"]},
            "becomes_tapped": ability.event == "permanent.tap", "mana_scope": "any_tap",
        },
        "cardinality": "each_member",
    }
    return {"kind": "triggered", "event": {"subscription": subscription}}
