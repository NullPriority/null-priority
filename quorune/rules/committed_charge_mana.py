from __future__ import annotations

"""Closed first-main mana allocation driven by an actual charge removal."""

from collections.abc import Mapping

from ..public_quantity_mana_model import PUBLIC_QUANTITY_MANA_CAPABILITY
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects

OPERATION = "remove_source_charge_for_mana"
CAPABILITY = "mana.production.committed_source_charge_removal"
REQUIREMENTS = (PUBLIC_QUANTITY_MANA_CAPABILITY, CAPABILITY)
COMPILED_EFFECT = FrozenMap({
    "op": OPERATION, "schema_version": 1, "player": "$controller",
    "card": "$source.zone_object", "source": "$source",
})
FIRST_MAIN_CONDITION = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "main"},
    {"field": "phase", "op": "eq", "value": "precombat_main"},
]})


def compiled_charge_mana_is_closed(effect):
    return (isinstance(effect, Mapping) and type(effect.get("schema_version")) is int
            and FrozenMap(effect) == COMPILED_EFFECT)


def committed_charge_mana_dependencies(program):
    if not any(effect["op"].casefold() == OPERATION
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FIRST_MAIN_CONDITION
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or program.requires_arbiter
            or len(program.effects) != 1 or not compiled_charge_mana_is_closed(program.effects[0])):
        raise ValueError("Charge-removal mana requires its standalone first-main trigger")
    return REQUIREMENTS


def charge_mana_source_context(source, program):
    if CAPABILITY in program.capability_dependencies and committed_charge_mana_dependencies(program):
        return {"source_logical_object_id": source.logical_object_id}
    return {}


def bind_charge_mana(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    if (not compiled_charge_mana_is_closed(effect)
            or item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "step.begin" or item.targets
            or (item.context.get("phase"), item.context.get("step")) != ("precombat_main", "main")
            or program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies or not committed_charge_mana_dependencies(program)):
        raise ValueError("Charge-removal mana requires its original resolving first-main trigger")
    identity = item.context.get("source_logical_object_id")
    if type(identity) is not str or not item.source_object_id or identity.rpartition("@")[0] != item.source_object_id:
        raise ValueError("Charge-removal mana lost the original source incarnation")
    source = host.state.cards.get(item.source_object_id)
    if source is None or source.logical_object_id != identity or source.zone != "battlefield" or source.phased_out:
        return None
    return {
        **COMPILED_EFFECT, "player": item.controller, "card": source.ref,
        "source": source.ref, "source_incarnation": identity,
    }
