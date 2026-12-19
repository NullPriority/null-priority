"""Bind Escalate mode offers to the ordinary mana, tap and discard owners."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
from itertools import combinations

from ...escalate_mana_model import EscalateManaModeSpec
from ...additional_cost_vocabulary import DISCARD_ONE_COST
from ..casting_additional_costs import FixedZoneChangeAdditionalCost
from ..escalate_tap_capabilities import bound_escalate_price
from ..modal_selection import canonical_modes
from ..tap_additional_cost import FixedTapAdditionalCost


def _escalate_selections(program, policy, response, *, hint):
    modes = response.get("modes", ())
    if not isinstance(modes, (list, tuple)) or any(type(mode) is not str for mode in modes):
        raise ValueError("Expected a sequence of mode identifiers")
    if modes:
        return (canonical_modes(program.target_schema, modes),)
    if hint:
        return tuple(
            selected for count in range(1, len(policy.mode_ids) + 1)
            for selected in combinations(policy.mode_ids, count)
        )
    return ()


def _escalate_quote(option, selected, schema):
    bound = deepcopy(option)
    bound["id"] = option["id"] + "+escalate:" + ",".join(selected)
    bound["escalate_base_option_id"] = option["id"]
    bound["label"] = str(option.get("label") or "Cast") + " with " + ", ".join(
        mode.replace("_", " ") for mode in selected
    )
    bound["target_schema"] = {
        "mode_count": len(selected), "min_modes": len(selected), "max_modes": len(selected),
        "modes": {mode: deepcopy(schema["modes"][mode]) for mode in selected},
    }
    return bound


def repeated_escalate_cost(
    unit: FixedTapAdditionalCost | FixedZoneChangeAdditionalCost, repetitions: int,
) -> dict | None:
    """Combine identical fixed selections so one object cannot pay twice.

    Casting authority comes from the bound policy and its payment leaf.
    """
    if type(repetitions) is not int or repetitions < 0:
        raise ValueError("Expected a nonnegative Escalate count")
    if not isinstance(unit, (FixedTapAdditionalCost, FixedZoneChangeAdditionalCost)) or unit.schema_version != 1:
        raise ValueError("Expected a fixed Escalate unit")
    if isinstance(unit, FixedZoneChangeAdditionalCost) and unit.operation != DISCARD_ONE_COST:
        raise ValueError("Unsupported Escalate movement")
    if not repetitions:
        return None
    return replace(unit, count=unit.count * repetitions).to_descriptor()


def with_escalate_mode_cost_options(program, schema, options, response, *, hint):
    # The caller may suppress source costs or augment them with granted costs.
    fields = {key for key in schema if isinstance(key, str) and key.startswith("escalate_")}
    if not fields:
        return options
    if len(fields) != 1 or program is None or not isinstance(response, Mapping):
        return []
    try:
        policy = bound_escalate_price(program, {key: schema[key] for key in fields})
        selections = _escalate_selections(program, policy, response, hint=hint)
        unit = None if isinstance(policy, EscalateManaModeSpec) else policy.unit()
        choices = []
        for selected in selections:
            if isinstance(policy, EscalateManaModeSpec):
                choices.append((selected, policy.additional_mana(selected), None))
                continue
            cost = repeated_escalate_cost(unit, policy.repetitions(selected))
            choice = unit.choice_field if isinstance(unit, FixedZoneChangeAdditionalCost) else "tap_cost_cards"
            if cost is None and not hint and response.get(choice):
                continue
            choices.append((selected, {}, cost))
    except (TypeError, ValueError):
        return []

    expanded = []
    for option in options:
        for selected, mana, cost in choices:
            bound = _escalate_quote(option, selected, program.target_schema)
            for symbol, count in mana.items():
                bound["requirements"][symbol] += count
            if cost is not None:
                bound["_additional_option_costs"] = [*bound.get("_additional_option_costs", ()), deepcopy(cost)]
            expanded.append(bound)
    return expanded
