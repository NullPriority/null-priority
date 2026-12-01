"""Closed reanimation and a second target's independent counter distribution."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value


CAPABILITY = "resolution.effect.reanimate_player_counter_allocation"
MECHANIC = "reanimate-player-counter-allocation"
TEMPLATE = "reanimate-player-counter-allocation-v1"
OPERATION = "offer_player_counter_allocation"
VERSION = 1
COUNTER = "+1/+1"
TOTAL = 4
DEPENDENCIES = (
    CAPABILITY, "zone.reanimate.fixed_target", "target.revalidate_resolution",
    "counter.producer.fixed_permanent_target_set_effect",
)
_TARGET_SCHEMA = FrozenMap({"groups": [
    {"id": "clause_0", "min": 1, "max": 1, "zones": ["graveyard"], "categories": ["card"],
     "owner_relation": "you", "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"]},
    {"id": "clause_1", "min": 1, "max": 1, "zones": ["player"], "categories": ["player"]},
]})
_EFFECTS = (
    FrozenMap({"op": "reanimate", "card": "$target_group.clause_0.0", "controller": "$controller", "tapped": False}),
    FrozenMap({"op": OPERATION, "schema_version": VERSION, "target": "$target_group.clause_1.0"}),
)


def compiled_result():
    return TEMPLATE, tuple(thaw_value(effect) for effect in _EFFECTS), thaw_value(_TARGET_SCHEMA), (MECHANIC, "cr-115-targets")


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or not isinstance(target_schema, Mapping)
            or not isinstance(effects, (list, tuple)) or len(effects) != len(_EFFECTS)
            or type(effects[1].get("schema_version")) is not int
            or effects[0].get("tapped") is not False
            or tuple(FrozenMap(effect) for effect in effects) != _EFFECTS
            or FrozenMap(target_schema) != _TARGET_SCHEMA):
        return ()
    from ..targets import target_plan

    target_plan(target_schema)
    return DEPENDENCIES


def program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and not any(effect.get("op") == OPERATION for effect in program.effects)):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    if not required or (program.event, program.active_zone) != ("resolve", "stack") or program.handlers:
        raise ValueError("A player counter allocation requires both original independent target clauses")
    return required


def validate_resolution_counter_allocation(shares, *, refs, counter_name, amount, maximum_targets, version):
    if (type(version) is not int or version != VERSION or type(maximum_targets) is not int
            or maximum_targets != TOTAL or counter_name != COUNTER or type(amount) is not int or amount != 1
            or not isinstance(shares, Mapping) or not 1 <= len(shares) <= TOTAL or set(shares) != set(refs)
            or any(type(ref) is not str or not ref or type(value) is not int or value < 1
                   for ref, value in shares.items()) or sum(shares.values()) != TOTAL):
        raise ValueError("The allocation requires four counters across at most four chosen permanents")
    return FrozenMap(shares)
