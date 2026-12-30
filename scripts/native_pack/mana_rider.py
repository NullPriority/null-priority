"""Lower the canonical immediate mana-trigger descriptor without card-name dispatch."""

from .context import COLORS


def lower(context, ability):
    if (
        context.schema_version < 4 or ability.event != "mana.tap.production"
        or ability.active_zone != "battlefield" or ability.effects or ability.handlers
        or ability.destination is not None or ability.cost_schema is not None
        or ability.target_schema is not None or ability.trigger_limit is not None
        or "current_ability_fragment_required" not in ability.coverage
    ):
        return None
    condition = ability.event_condition
    if not isinstance(condition, dict) or set(condition) != {"fixed_triggered_mana"}:
        return None
    binding = condition["fixed_triggered_mana"]
    if not isinstance(binding, dict) or set(binding) != {
        "output", "produced_color", "schema_version", "scope", "subject",
    }:
        return None
    if (
        type(binding["schema_version"]) is not int or binding["schema_version"] != 1
        or binding["scope"] != "attached" or binding["subject"] != "land"
        or binding["produced_color"] is not None
    ):
        return None
    output = binding["output"]
    if not isinstance(output, dict) or not output or any(
        symbol not in COLORS or type(amount) is not int or not 0 < amount < 2**31
        for symbol, amount in output.items()
    ):
        return None
    return {
        "kind": "immediate_mana_rider",
        "rider": {
            "kind": "attached_land", "fixed_bundle": [output.get(symbol, 0) for symbol in COLORS],
        },
    }
