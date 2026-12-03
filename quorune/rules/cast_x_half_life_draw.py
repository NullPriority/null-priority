"""Round the sealed X of an original self-cast life-and-draw trigger."""

from ..query_effect_amount_model import (
    CAST_X_HALF_LIFE_DRAW_CAPABILITY, CAST_X_HALF_LIFE_DRAW_VERSION, CastXAmountSpec, PublicQueryAmountError,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .casting_additional_costs import announced_cost_x
from .discover_capability_shapes import original_source_cast_condition


def cast_x_half_life_draw_effects():
    amount = CastXAmountSpec(schema_version=CAST_X_HALF_LIFE_DRAW_VERSION).to_dict()
    return (
        {"op": "life", "player": "$controller", "delta": amount},
        {"op": "draw", "player": "$controller", "count": dict(amount), "private": True},
    )


def validate_cast_x_half_life_draw_program(program):
    if (
        (program.event, program.active_zone) != ("spell.cast", "stack")
        or not program.ability_id.startswith("trigger:")
        or FrozenMap(program.event_condition or {}) != original_source_cast_condition()
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.destination is not None
        or program.trigger_limit is not None
        or program.handlers
        or thaw_value(tuple(program.effects)) != list(cast_x_half_life_draw_effects())
    ):
        raise PublicQueryAmountError("Rounded cast X requires the original self-cast gain-then-draw trigger")


def capture_cast_x_half_life_draw_amount(host, source, program, event, context):
    if CAST_X_HALF_LIFE_DRAW_CAPABILITY not in program.capability_dependencies:
        return None
    validate_cast_x_half_life_draw_program(program)
    return announced_cost_x(original_self_cast_stack_item(host, source, event, context).x_value)


def original_self_cast_stack_item(host, source, event, context):
    """Read the original committed casting object before a trigger is stacked."""
    if (
        event != "spell.cast"
        or source.zone != "stack"
        or context.get("has_x_cost") is not True
        or context.get("card") != source.ref
        or context.get("object_id") != source.object_id
        or context.get("logical_object_id") != source.logical_object_id
        or context.get("controller") != source.controller
    ):
        raise PublicQueryAmountError("Rounded cast X requires the original committed cast occurrence")
    item = next((item for item in host.state.stack if item.ref == context.get("stack")), None)
    if item is None or (item.kind, item.card_object_id, item.controller) != ("spell", source.object_id, source.controller):
        raise PublicQueryAmountError("The cast occurrence lost its original committed spell item")
    return item


def resolve_cast_x_half_life_draw_amount(item):
    amount = item.x_value
    context = item.context
    if (
        item.kind != "triggered_ability"
        or context.get("event") != "spell.cast"
        or context.get("has_x_cost") is not True
        or not item.source_object_id
        or context.get("object_id") != item.source_object_id
        or type(amount) is not int
        or amount < 0
    ):
        raise PublicQueryAmountError("The triggered ability lost its original committed cast X")
    return amount // 2
