"""A fixed nonland return draws using the committed pre-move controller."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import nested_effects


FIELD = "return_draw_if_controlled_version"
DEPENDENCIES = (
    "permanent.return.owner_hand", "target.permanent.characteristic_predicate", "target.revalidate_resolution",
    "zone.draw.library_to_hand",
)


def return_controlled_draw_effect():
    return {"op": "bounce", "card": "$target.0", FIELD: 1}


def return_controlled_draw_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"], "count": 1}


def return_controlled_draw_node_dependencies(effect, schema):
    if (not isinstance(schema, Mapping) or type(schema.get("count")) is not int
            or type(effect.get(FIELD)) is not int or FrozenMap(effect) != FrozenMap(return_controlled_draw_effect())
            or FrozenMap(schema) != FrozenMap(return_controlled_draw_schema())):
        return ()
    return DEPENDENCIES


def return_controlled_draw_program_dependencies(program):
    effects = tuple(nested_effects((program.effects, program.handlers, program.cost_schema)))
    if not any(FIELD in effect for effect in effects):
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack") or program.handlers
            or program.cost_schema is not None or program.event_condition is not None
            or len(program.effects) != 1):
        raise ValueError("The controlled return and draw need their original single spell instruction")
    required = return_controlled_draw_node_dependencies(program.effects[0], program.target_schema)
    if not required:
        raise ValueError("The controlled return needs one original nonland permanent target")
    return required


def committed_return_draw(result, *, actor):
    if result.origin_controller != actor:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        "op": "draw", "player": actor, "count": 1, "private": True,
    }),))
