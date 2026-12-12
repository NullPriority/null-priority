"""A draw-step trigger counts active opponents' current public hand sizes."""

from collections.abc import Mapping

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .draw_step_drawing_settlement import controller_draw_step_condition


CAPABILITY = "quantity_expression.opponents_at_public_hand_threshold"
KIND = "draw_step_opponents_at_most_one_card"
TEMPLATE = "draw-step-opponents-with-at-most-one-card-v1"
AMOUNT = FrozenMap({"kind": KIND, "schema_version": 1})
DEPENDENCIES = (CAPABILITY, "zone.draw.library_to_hand", "trigger.effect.fixed_event",
                "trigger.placement.apnap")


def uses(value):
    return isinstance(value, Mapping) and value.get("kind") == KIND


def count_draw_effect():
    return {"op": "draw", "player": "$controller", "count": dict(AMOUNT), "private": True}


def node_dependencies(effects, target_schema):
    if (target_schema is not None or len(effects) != 1
            or not uses(effects[0].get("count"))):
        return ()
    effect = effects[0]
    if (effect["private"] is not True or type(effect["count"].get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(count_draw_effect())):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    if not (CAPABILITY in program.capability_dependencies
            or any(uses(effect.get("count")) for effect in program.effects)):
        return ()
    dependencies = node_dependencies(program.effects, program.target_schema)
    if (not dependencies or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(controller_draw_step_condition())):
        raise ValueError("Opponent hand-count draw requires its original private controller draw-step trigger")
    return dependencies


def resolve(host, value, item):
    program = host.semantics.get(item.semantic_key)
    if (FrozenMap(value) != AMOUNT or type(value.get("schema_version")) is not int
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not set(runtime_dependencies(program)) <= set(program.capability_dependencies)
            or CAPABILITY not in program.capability_dependencies
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.context.get("event"), item.context.get("step")) != ("step.begin", "draw")
            or item.controller not in host.active_seats):
        raise ValueError("Opponent hand-count draw lost its original admitted draw step")
    sizes = [(seat, len(host.state.players[seat].zones["hand"])) for seat in host.active_seats]
    return native.OutcomeTemplates.opponents_with_at_most_one_card(item.controller, sizes)
