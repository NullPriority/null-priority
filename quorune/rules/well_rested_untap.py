"""A provider-scoped limited untap grant with three fixed ordered results."""

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .trigger_limits import TriggerLimitSpec


CAPABILITY = "trigger.effect.granted_untap_counters_life_draw"
MECHANIC = "granted-untap-counters-life-draw"
TEMPLATE = "granted-untap-counters-life-draw-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger", "life.change.effect", "zone.draw.library_to_hand",
)
CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}


def instructions():
    return (
        {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "amount": 2, "source": "$source"},
        {"op": "life", "player": "$controller", "delta": 2},
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
    )


def compile_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone)
            == ("permanent.untap", "source_public_tap_state_transition", "battlefield")
            and binding.event_condition == CONDITION and body == binding.body
            and native.native_granted_untap_counters_life_draw_body(body)):
        return TEMPLATE, instructions(), None, (MECHANIC, "cr-122-counters", "cr-119-life", "cr-121-drawing-a-card")
    return None


def has_instructions(effects, targets):
    return (targets is None and tuple(map(FrozenMap, effects)) == tuple(map(FrozenMap, instructions()))
            and all(type(row[field]) is int for row, field in zip(effects, ("amount", "delta", "count"), strict=True))
            and effects[2]["private"] is True)


def node_dependencies(effects, target_schema, cost_schema):
    return DEPENDENCIES if cost_schema is None and has_instructions(effects, target_schema) else ()


def program_dependencies(program):
    if (MECHANIC not in program.coverage
            and not (program.event == "permanent.untap" and CAPABILITY in program.capability_dependencies)):
        return ()
    required = node_dependencies(program.effects, program.target_schema, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("permanent.untap", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(CONDITION) or program.handlers
            or not program.provenance.get("granted_only") or program.trigger_limit != TriggerLimitSpec().to_dict()):
        raise ValueError("Untap counters, life and draw require the original limited attached grant")
    return (*required, "trigger.usage.once_per_turn")
