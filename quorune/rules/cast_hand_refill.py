"""Draw to the fixed seven-card threshold on an actual self-cast trigger."""
from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "trigger.cast.controller_hand_refill"
TEMPLATE = "cast-controller-hand-refill-v1"
FIELD = "cast_controller_hand_refill"
LIMIT = 7
CONDITION = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST,
                                          amount=LIMIT - 1)
EFFECT = {"op": "draw", "player": "$controller", FIELD: 1}
DEPENDENCIES = (
    CAPABILITY, "trigger.condition.fixed_public_state", "trigger.placement.apnap",
    "trigger.event.normalized_spell_cast", "zone.draw.library_to_hand",
)


def program_dependencies(program):
    if not (contains_nested_key((program.effects, program.handlers), FIELD)
            or CAPABILITY in program.capability_dependencies):
        return ()
    from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD

    expected = FrozenMap({"all": [
        {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "card", "op": "eq", "value": "$source.ref"},
        ]},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy",
         "value": True, "condition": CONDITION.to_dict()},
    ]})

    if (program.event != "spell.cast" or program.active_zone != "stack" or program.target_schema is not None
            or program.handlers or program.cost_schema is not None
            or "intervening_condition" not in program.coverage or len(program.effects) != 1
            or type(program.effects[0].get(FIELD)) is not int or dict(program.effects[0]) != EFFECT
            or FrozenMap(program.event_condition or {}) != expected):
        raise ValueError("Hand refill requires its exact self-cast and intervening hand-size condition")
    return DEPENDENCIES


def recheck_refill(host, program, context, controller, source_object_id):
    if not program_dependencies(program) or (context.get("event") != "spell.cast"
            or context.get("object_id") != source_object_id
            or type(context.get("logical_object_id")) is not str or not context["logical_object_id"]
            or controller not in host.active_seats):
        raise ValueError("Hand refill lost its committed self-cast or current trigger controller")
    return len(host.state.players[controller].zones["hand"]) < LIMIT


def bind_refill(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (raw != EFFECT or program is None or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or not recheck_refill(host, program, item.context, item.controller, item.source_object_id)):
        raise ValueError("Hand refill lost its resolving self-cast trigger")
    count = LIMIT - len(host.state.players[item.controller].zones["hand"])
    return {"op": "draw", "player": item.controller, "count": count}
