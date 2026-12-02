"""Qualify all current draw recipients before a shared creature destruction.

The atomic draw snapshot uses the public object query, while both instructions
commit with the normal APNAP draw and mass destruction owners.
"""

from collections.abc import Mapping

from ..affected_permanents import AffectedPermanentSetSpec
from ..object_query import ObjectQuerySpec, query_objects
from ..replacement.immutable import FrozenMap
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison


CAPABILITY = "resolution.effect.creature_control_draw_then_destroy"
MECHANIC = "creature-control-draw-then-destroy"
TEMPLATE = "creature-control-draw-then-destroy-v1"
FIELD = "creature_control_draw_query"
DEPS = (CAPABILITY, "zone.draw.library_to_hand", "permanent.destroy.fixed_set",
        "state_query.permanent.public_state_predicate")
DESTRUCTION_MECHANICS = ("destroy", "destroy-fixed-set")


def draw_query(*, minimum_power=None):
    if minimum_power is None:
        return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), minimum_color_count=2)
    return ObjectQuerySpec(
        zones=("battlefield",), types_all=("creature",),
        numeric_characteristic=TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, minimum_power,
        ),
    )


def effects_for(query):
    return (
        {"op": "draw_each_player", "count": 1, "private": True, FIELD: query.to_dict()},
        {"op": "destroy_all", "source": "$source",
         "set": AffectedPermanentSetSpec(query=ObjectQuerySpec(
             zones=("battlefield",), types_all=("creature",),
         )).to_dict()},
    )


def _validated_query(effect):
    if not isinstance(effect, Mapping) or not isinstance(effect.get(FIELD), Mapping):
        raise ValueError("Qualified draw needs its complete public query")
    query = ObjectQuerySpec.from_dict(effect[FIELD])
    numeric = query.numeric_characteristic
    expected = draw_query(minimum_power=numeric.value if numeric is not None else None)
    if (query != expected or type(effect.get("count")) is not int or effect.get("private") is not True
            or FrozenMap(effect) != FrozenMap(effects_for(query)[0])):
        raise ValueError("Qualified draw accepts only one current creature predicate and a fixed single draw")
    return query


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 2 or FIELD not in effects[0]:
        return ()
    query = _validated_query(effects[0])
    if FrozenMap(effects[1]) != FrozenMap(effects_for(query)[1]):
        return ()
    return DEPS


def program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    deps = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    if (not deps or (program.event, program.active_zone) != ("resolve", "stack")
            or program.handlers or program.event_condition is not None):
        raise ValueError("Qualified draw requires the original complete draw and destruction spell")
    return deps


def bind_creature_control_draw(host, item, effect):
    if FIELD not in effect:
        return effect
    program = host.semantics.get(item.semantic_key)
    if (program is None or not program_dependencies(program) or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or FrozenMap(effect) != FrozenMap(program.effects[0])):
        raise ValueError("Qualified draw lost its original authorized resolving spell")
    query = _validated_query(effect)
    eligible = {row.controller for row in query_objects(host.affected_permanent_object_rows(item.controller), query)}
    return {"op": "draw_each_player", "count": 1, "private": True,
            "players": [seat for seat in host.apnap_order() if seat in eligible]}
