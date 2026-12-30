"""Lower the canonical immediate mana-trigger descriptor without card-name dispatch."""

from .context import COLORS


_ATTACHED_SUBJECTS = frozenset(("land", "forest"))


def _fixed_bundle_rider(binding):
    if set(binding) != {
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


def _chosen_color_rider(binding):
    if set(binding) != {
        "basic_only", "output", "produced_color", "schema_version", "scope", "subject",
    }:
        return None
    subject = binding["subject"]
    if (
        type(binding["schema_version"]) is not int or binding["schema_version"] != 3
        or binding["scope"] != "attached" or subject not in _ATTACHED_SUBJECTS
        or binding["produced_color"] is not None or binding["basic_only"] is not False
    ):
        return None
    output = binding["output"]
    if (
        not isinstance(output, dict)
        or set(output) != {"amount", "fixed_alternative", "kind", "restriction", "schema_version"}
        or output["kind"] != "source_chosen_color_mana"
        or type(output["schema_version"]) is not int or output["schema_version"] != 1
        or type(output["amount"]) is not int or not 0 < output["amount"] < 2**31
        or output["fixed_alternative"] is not None or output["restriction"] is not None
    ):
        return None
    return {
        "kind": "immediate_mana_rider",
        "rider": {
            "kind": "attached_chosen_color",
            "subject": subject,
            "amount": output["amount"],
        },
    }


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
    if not isinstance(binding, dict):
        return None
    if context.schema_version >= 6:
        if chosen := _chosen_color_rider(binding):
            return chosen
    return _fixed_bundle_rider(binding)
