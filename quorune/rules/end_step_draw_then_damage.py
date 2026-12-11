"""Use the original end-step player and check their current hand after their draw."""

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "trigger.result.end_step_draw_then_opponent_hand_damage"
TEMPLATE = "scheduled-end-step-draw-then-opponent-hand-damage-v1"
FIELD = "end_step_draw_then_hand_damage_version"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.scheduled_player_result", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.draw.library_to_hand", "damage.amount.positive",
    "damage.result.player_life", "damage.source.stack_current_or_lki",
)


def condition():
    return {"all": [{"field": "step", "op": "eq", "value": "end_step"}]}


def effects():
    return (
        {"op": "draw", "player": "$context.player", "count": 1, "private": True},
        {"op": "damage", "source": "$source", "target": "$context.player", "amount": 2, FIELD: 1},
    )


def node_dependencies(proposed, target_schema):
    if (target_schema is not None or len(proposed) != 2 or proposed[0].get("private") is not True
            or type(proposed[0].get("count")) is not int or type(proposed[1].get("amount")) is not int
            or type(proposed[1].get(FIELD)) is not int
            or not native.native_turn_result_fields(proposed, target_schema, effects(), None)):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    from .scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE

    required = node_dependencies(program.effects, program.target_schema)
    if not required or not native.native_closed_turn_result(
        program, ("trigger:", "step.begin", "battlefield"), (effects(), None, condition()),
        (SCHEDULED_PLAYER_DEPARTURE_COVERAGE,), None,
    ):
        raise ValueError("End-step draw and damage require the original scheduled player and complete ordered effects")
    return required


def bind_damage(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    seat = item.context.get("player")
    if (program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or item.context.get("currently_resolving") is not True or item.context.get("step") != "end_step"
            or item.context.get("event") != "step.begin" or type(seat) is not str or seat not in host.state.players
            or type(raw.get(FIELD)) is not int or type(raw.get("amount")) is not int
            or FrozenMap(raw) != FrozenMap(effects()[1])):
        raise ValueError("The end-step damage lost the original scheduled player and resolving trigger")
    if seat not in host.active_seats or not native.end_step_draw_opponent_hand_damage_applies(
        item.controller, seat, len(host.state.players[seat].zones["hand"]),
    ):
        return None
    return {key: value for key, value in raw.items() if key != FIELD}
