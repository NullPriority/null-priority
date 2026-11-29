"""A fixed-price permanent land copy retaining the resolving activation."""

from __future__ import annotations

from collections.abc import Mapping

from ..compiler.direct_target import DirectPermanentTargetSpec
from ..replacement.immutable import thaw_value


LAND_SELF_COPY_VERSION = "land_self_copy_version"
LAND_SELF_COPY_TEMPLATE = "persistent-land-self-copy-v1"
LAND_SELF_COPY_CAPABILITY = "continuous.resolution.land_self_copy_retains_activation"
LAND_SELF_COPY_DEPENDENCIES = (LAND_SELF_COPY_CAPABILITY, "target.revalidate_resolution")
LAND_SELF_COPY_COST_TEXT = "{2}, {T}"
LAND_SELF_COPY_MANA = (("GENERIC", 2),)
_EFFECT = {
    "op": "copy_until_end_of_turn", LAND_SELF_COPY_VERSION: 1,
    "source": "$source.zone_object", "target": "$target.0",
}


def land_self_copy_target_schema() -> dict:
    return DirectPermanentTargetSpec(types_any=("land",)).to_target_schema()


def land_self_copy_effect() -> dict:
    return dict(_EFFECT)


def is_land_self_copy_effect(effect) -> bool:
    return isinstance(effect, Mapping) and LAND_SELF_COPY_VERSION in effect


def validate_land_self_copy_effect(effect, *, resolved=False) -> None:
    if (not is_land_self_copy_effect(effect) or type(effect[LAND_SELF_COPY_VERSION]) is not int
            or effect[LAND_SELF_COPY_VERSION] != 1):
        raise ValueError("Land self-copy requires its exact descriptor version")
    if not resolved:
        if dict(effect) != _EFFECT:
            raise ValueError("Land self-copy requires its bound source and one land target")
        return
    if (set(effect) - {"reason", "_runtime_source"} != set(_EFFECT)
            or effect["op"] != _EFFECT["op"]
            or not isinstance(effect["target"], str) or not effect["target"]
            or (effect["source"] is not None and (not isinstance(effect["source"], str) or not effect["source"]))):
        raise ValueError("Resolved land self-copy requires its original source and land target")


def is_land_self_copy_cost(cost) -> bool:
    expected = {
        "text": LAND_SELF_COPY_COST_TEXT, "mana": {**dict.fromkeys("WUBRGC", 0), **dict(LAND_SELF_COPY_MANA)},
        "complex_symbols": [], "tap_source": True, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    }
    value = thaw_value(cost)
    return (isinstance(value, dict) and value == expected
            and all(type(value[key]) is type(item) for key, item in expected.items())
            and all(type(amount) is int for amount in value["mana"].values()))


def land_self_copy_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (len(effects) != 1 or "cr-115-targets" not in mechanic_ids
            or thaw_value(target_schema) != land_self_copy_target_schema()):
        return ()
    try:
        validate_land_self_copy_effect(effects[0])
    except (TypeError, ValueError):
        return ()
    return LAND_SELF_COPY_DEPENDENCIES


def land_self_copy_runtime_dependencies(program):
    if not any(is_land_self_copy_effect(effect) for effect in program.effects):
        return ()
    required = land_self_copy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=("cr-115-targets",),
    )
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or program.destination is not None
            or not is_land_self_copy_cost(program.cost_schema)):
        raise ValueError("Land self-copy requires its ordinary two-mana and tap activation")
    return required


def is_closed_land_self_copy_program(program) -> bool:
    try:
        required = land_self_copy_runtime_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
