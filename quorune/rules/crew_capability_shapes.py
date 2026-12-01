from __future__ import annotations

"""Strict CardProgram capability shape for ordinary printed Crew."""

from typing import Any, Iterable, Mapping, Sequence

from ..crew import CREW_CAPABILITY_ID, CREW_MECHANIC_ID, RESOLVED_CREW_EVENT, RESOLVED_CREW_CAPABILITY
from ..saddle import SADDLE_CAPABILITY, SADDLE_OPERATION


VEHICLE_ANIMATION_CAPABILITY = "continuous.resolution.target_vehicle_animation"
VEHICLE_ANIMATION_MECHANIC = "fixed-targeted-vehicle-animation"
VEHICLE_ANIMATION_OPERATION = "add_types_until_end_of_turn"


def vehicle_animation_effect() -> dict[str, Any]:
    return {"op": VEHICLE_ANIMATION_OPERATION, "card": "$target.0", "types": ["Artifact", "Creature"]}


def vehicle_animation_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (VEHICLE_ANIMATION_MECHANIC not in mechanic_ids or len(effects) != 1
            or not isinstance(target_schema, Mapping)):
        return ()
    from ..replacement.immutable import thaw_value

    if thaw_value(effects[0]) != vehicle_animation_effect():
        return ()
    schema = thaw_value(target_schema)
    cardinality = {"up_to": 1} if "up_to" in schema else {"count": 1}
    field = next(iter(cardinality))
    base = {"zones": ["battlefield"], "categories": ["permanent"], "subtypes_any": ["vehicle"], **cardinality}
    if type(schema.get(field)) is not int or schema not in (
        base, {**base, "controller_relation": "you"}, {**base, "controller_relation": "you", "source_exclusion": True},
    ):
        return ()
    if "source_exclusion" in schema and schema["source_exclusion"] is not True:
        return ()
    return (
        VEHICLE_ANIMATION_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "target.permanent.characteristic_predicate", "target.revalidate_resolution",
    )


def vehicle_animation_runtime_dependencies(program):
    matched = any(effect.get("op") == VEHICLE_ANIMATION_OPERATION and effect.get("card") == "$target.0"
                  for effect in program.effects)
    if not matched and VEHICLE_ANIMATION_CAPABILITY not in program.capability_dependencies:
        return ()
    owned = vehicle_animation_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                               mechanic_ids=program.coverage)
    if not owned:
        raise ValueError("Vehicle animation requires its exact target and continuous type change")
    return owned


def resolved_crew_runtime_dependencies(program):
    if program.event != RESOLVED_CREW_EVENT and RESOLVED_CREW_CAPABILITY not in program.capability_dependencies:
        return ()
    required = vehicle_animation_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                                    mechanic_ids=program.coverage)
    if (program.event != RESOLVED_CREW_EVENT or program.active_zone != "battlefield" or not required
            or program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
            or program.target_schema.get("source_exclusion") is not True):
        raise ValueError("Resolved Crew trigger requires its current source and the closed other Vehicle role")
    return (RESOLVED_CREW_CAPABILITY, *required)


def is_closed_vehicle_animation_program(program):
    owned = vehicle_animation_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                               mechanic_ids=program.coverage)
    return bool(owned) and set(owned).issubset(program.capability_dependencies)


_COST_FIELDS = frozenset(
    {
        "text",
        "mana",
        "complex_symbols",
        "tap_source",
        "untap_source",
        "discard_source",
        "sacrifice_source",
        "exile_source",
        "life_payment",
        "energy_payment",
        "loyalty_delta",
        "choices",
        "uncompiled_costs",
        "crew",
    }
)
_MANA_KEYS = frozenset({"GENERIC", "W", "U", "B", "R", "G", "C"})


def ordinary_saddle_node_capabilities(
    *, effects: Sequence[Mapping[str, Any]], target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str], cost_schema: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    if ({str(value).casefold() for value in mechanic_ids} != {"saddle"}
        or target_schema is not None or len(effects) != 1
        or dict(effects[0]) != {"op": SADDLE_OPERATION, "card": "$source.zone_object"}):
        return ()
    return (SADDLE_CAPABILITY,) if _fixed_power_tap_cost(cost_schema, "saddle") else ()


def ordinary_crew_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    cost_schema: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if mechanics != {CREW_MECHANIC_ID}:
        return ()
    if target_schema is not None or len(effects) != 1:
        return ()
    if dict(effects[0]) != {
        "op": "add_types_until_end_of_turn",
        "card": "$source.zone_object",
        "types": ["Artifact", "Creature"],
    }:
        return ()
    return (CREW_CAPABILITY_ID,) if _fixed_power_tap_cost(cost_schema, "crew") else ()


def _fixed_power_tap_cost(cost_schema: Mapping[str, Any] | None, kind: str) -> bool:
    fields = (_COST_FIELDS - {"crew"}) | {kind}
    if not isinstance(cost_schema, Mapping) or (frozenset(cost_schema) != fields
        and not (kind == "saddle" and frozenset(cost_schema) == fields | {"source_counter_removal_cost"}
            and cost_schema["source_counter_removal_cost"] is None)):
        return False
    threshold = cost_schema.get(kind)
    if type(threshold) is not int or threshold < 0 or cost_schema.get("text") != f"{kind.title()} {threshold}":
        return False
    mana = cost_schema.get("mana")
    if (
        not isinstance(mana, Mapping)
        or frozenset(mana) != _MANA_KEYS
        or any(type(value) is not int or value != 0 for value in mana.values())
    ):
        return False
    if cost_schema.get("complex_symbols") != []:
        return False
    if any(
        cost_schema.get(field)
        for field in (
            "tap_source",
            "untap_source",
            "discard_source",
            "sacrifice_source",
            "exile_source",
            "life_payment",
            "energy_payment",
            "choices",
            "uncompiled_costs",
        )
    ):
        return False
    if cost_schema.get("loyalty_delta") is not None:
        return False
    return True


__all__ = ["ordinary_crew_node_capabilities", "ordinary_saddle_node_capabilities"]
