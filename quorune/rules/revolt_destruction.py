"""Resolve a single announced creature destroy only within the current revolt ceiling."""

from ..public_history_query_model import PublicHistoryQuerySpec, public_history_query_value
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap
from ..selection.target_query import target_identity_matches_snapshot
from .effect_shape_walkers import contains_nested_key


FIELD = "revolt_mana_value_destruction_version"
CAPABILITY = "permanent.destroy.revolt_mana_value"
TEMPLATE = "revolt-mana-value-destruction-v1"
_DEPARTURE = PublicHistoryQuerySpec("permanent_left")
_REQUIREMENTS = (
    CAPABILITY, "permanent.destroy.effect", "target.revalidate_resolution", *_DEPARTURE.capability_dependencies,
)


def revolt_destruction_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}


def revolt_destruction_effect():
    return {"op": "destroy", "card": "$target.0", FIELD: 1}


def revolt_destruction_node_capabilities(effects, target_schema, mechanics):
    if (len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(revolt_destruction_effect())
            or FrozenMap(target_schema or {}) != FrozenMap(revolt_destruction_schema())
            or type(target_schema["count"]) is not int or not {"destroy", "cr-115-targets"} <= set(mechanics)):
        return ()
    return _REQUIREMENTS


def revolt_destruction_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.target_schema, program.handlers), FIELD)):
        return ()
    required = revolt_destruction_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("Revolt destruction requires an ordinary resolving spell and one unrestricted creature target")
    return required


def bind_revolt_mana_value_destruction(host, item, effect):
    from ..native_rules import native
    DestructionCompiler = native.DestructionCompiler

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not revolt_destruction_program_dependencies(program) or tuple(program.effects) != (effect,)
            or item.kind not in {"spell", "spell_copy"} or len(item.targets) != 1
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True):
        raise ValueError("Revolt destruction requires its original resolving creature target")
    ref, = item.targets
    snapshot = item.context.get("target_snapshots", {}).get(ref, {})
    if not target_identity_matches_snapshot(host, ref, snapshot):
        return None
    card = host.state.cards[snapshot["object_id"]]
    mana_value = public_mana_value(host._effective_card_data(card))
    departures = public_history_query_value(host.state, item.controller, _DEPARTURE)
    if type(departures) is not int or departures < 0:
        raise ValueError("Revolt destruction requires the controller's complete current turn history")
    if DestructionCompiler.revolt_mana_value_allows_destroy(mana_value, departures > 0):
        return {"op": "destroy", "card": ref}
    return None
