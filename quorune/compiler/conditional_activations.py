"""Recognize only complete, priced conditional-activation programs."""
from __future__ import annotations

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from ..semantic_runtime.conditional_activations import (
    ARTIFACT_REVEAL, CAST_DEPS, ENTRY_COUNTERS, ENTRY_DEPS, FREE_CAST, REVEAL_DEPS,
)


def _tap_cost(generic):
    return {
        "text": ("{" + str(generic) + "}, " if generic else "") + "{T}",
        "mana": {**dict.fromkeys("WUBRGC", 0), "GENERIC": generic},
        "complex_symbols": [], "tap_source": True, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    }


def is_closed_conditional_activation(program):
    if (program.event != "activate" or program.active_zone != "battlefield"
            or not program.effects or not isinstance(program.effects[-1], Mapping)
            or not program.cost_schema):
        return False
    op = program.effects[-1].get("op")
    effects = [{"op": op}]
    targets = None
    if op == ARTIFACT_REVEAL:
        deps, generic = REVEAL_DEPS, 2
        effects.insert(0, {"op": "surveil", "player": "$controller", "count": 2})
    elif op == ENTRY_COUNTERS:
        deps, generic = ENTRY_DEPS, 1
    elif op == FREE_CAST:
        deps, generic = CAST_DEPS, 0
        targets = {"zones": ["player"], "categories": ["player"], "controller_relation": "active_player",
                   "player_relation": "opponent", "count": 1}
    else:
        return False
    cost = thaw_value(program.cost_schema)
    expected = _tap_cost(generic)
    return (set(deps) <= set(program.capability_dependencies)
            and cost == expected and all(type(cost[k]) is type(v) for k, v in expected.items())
            and all(type(v) is int for v in cost["mana"].values())
            and thaw_value(program.target_schema) == targets
            and [thaw_value(row) for row in program.effects] == effects
            and (targets is None or type(program.target_schema["count"]) is int))
