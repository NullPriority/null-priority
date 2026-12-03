"""Closed targeted destruction with a controller-departure threshold at resolution."""

from collections.abc import Mapping
from math import isfinite

from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY, PublicHistoryQuerySpec, public_history_query_value
from ..replacement.immutable import thaw_value
from ..selection.target_query import target_identity_matches_snapshot
from .effect_shape_walkers import nested_effects


FIELD = "revolt_destruction"
TEMPLATE = "targeted-creature-revolt-mana-value-destruction-v1"
CAPABILITY = "permanent.destroy.targeted_revolt_mana_value"
DEPENDENCIES = (
    CAPABILITY, "permanent.destroy.effect", "target.revalidate_resolution", PUBLIC_HISTORY_QUERY_CAPABILITY,
)


def target_schema():
    from ..compiler.direct_target import direct_permanent_target_spec

    return direct_permanent_target_spec("target creature").to_target_schema()


def revolt_destruction_effect(base_max, revolt_max):
    if (type(base_max) is not int or type(revolt_max) is not int
            or not 0 <= base_max < revolt_max <= 20):
        raise ValueError("Revolt destruction requires two distinct ascending printed bounds")
    return {"op": "destroy", "card": "$target.0", FIELD: {
        "schema_version": 1, "base_max": base_max, "revolt_max": revolt_max,
    }}


def revolt_destruction_node_capabilities(effects, schema):
    if len(effects) != 1 or thaw_value(schema) != target_schema() or type(schema["count"]) is not int:
        return ()
    effect = thaw_value(effects[0])
    try:
        bounds = effect[FIELD]
        if (type(bounds["schema_version"]) is int
                and effect == revolt_destruction_effect(bounds["base_max"], bounds["revolt_max"])):
            return DEPENDENCIES
    except (KeyError, TypeError, ValueError):
        pass
    return ()


def revolt_destruction_runtime_dependencies(program):
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = revolt_destruction_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None or program.event_condition is not None or program.handlers):
        raise ValueError("Revolt destruction requires its original one-target resolving spell")
    return required


def is_closed_revolt_destruction_program(program):
    try:
        required = revolt_destruction_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind_revolt_destruction(host, item, raw_effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_revolt_destruction_program(program) or raw_effect != program.effects[0]
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True):
        raise ValueError("Revolt destruction must retain its original trusted resolving instruction")
    ref = host._semantic_value(raw_effect["card"], item)
    snapshots = item.context.get("target_snapshots", {})
    original = snapshots.get(ref)
    if (not isinstance(original, Mapping) or not original.get("object_id")
            or type(original.get("zone_change_counter")) is not int
            or not target_identity_matches_snapshot(host, ref, original)):
        return None
    live = host._target_snapshot(ref)
    value = live.get("mana_value")
    if (live.get("zone") != "battlefield" or live.get("category") != "permanent"
            or type(value) not in {int, float} or not isfinite(value) or value < 0
            or "creature" not in host._type_parts(str(live.get("type_line") or ""))[0]):
        return None
    departures = public_history_query_value(host.state, item.controller, PublicHistoryQuerySpec("permanent_left"))
    if departures is None:
        raise ValueError("The current turn's controller departure history is unavailable")
    bounds = raw_effect[FIELD]
    maximum = bounds["revolt_max"] if departures else bounds["base_max"]
    return {"op": "destroy", "card": ref} if value <= maximum else None
