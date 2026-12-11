"""Admit a land only while its current graveyard incarnation was actually milled this turn."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..turn_history import current_graveyard_incarnation_qualifies


PREDICATE = "current_turn_milled_land"
CAPABILITY = "target.graveyard.current_turn_milled_land"
DEPENDENCIES = (CAPABILITY, "zone.reanimate.fixed_target", "target.revalidate_resolution", "zone.mill.fixed")


def target_schema():
    return {"zones": ["graveyard"], "categories": ["card"], "types_any": ["land"],
            "owner_relation": "any", "predicate": PREDICATE, "count": 1}


def target_matches(host, card, types):
    return "land" in types and card is not None and current_graveyard_incarnation_qualifies(
        host.state.turn_history, turn_sequence=host.state.turn_sequence, card=card, qualification="milled_this_turn",
    )


def node_dependencies(effects, schema):
    expected = {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": True}
    if (not isinstance(schema, Mapping) or type(schema.get("count")) is not int
            or FrozenMap(schema) != FrozenMap(target_schema()) or len(effects) != 1
            or effects[0].get("tapped") is not True or FrozenMap(effects[0]) != FrozenMap(expected)):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    schema = program.target_schema
    marked = isinstance(schema, Mapping) and schema.get("predicate") == PREDICATE
    if not marked and CAPABILITY not in getattr(program, "capability_dependencies", ()):
        return ()
    required = node_dependencies(program.effects, schema)
    if not required or (program.event, program.active_zone) != ("activate", "battlefield") or program.event_condition is not None:
        raise ValueError("Milled land return requires its original activated graveyard target and tapped entry")
    return required
