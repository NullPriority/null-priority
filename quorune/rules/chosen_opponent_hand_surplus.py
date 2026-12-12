"""An untargeted opponent choice over the public hand-size difference."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


FIELD = "chosen_opponent_hand_surplus_version"
CAPABILITY = "resolution.draw.chosen_opponent_hand_surplus"
TEMPLATE = "entry-chosen-opponent-hand-surplus-draw-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
    "trigger.placement.apnap", "zone.draw.library_to_hand",
)


def instruction():
    return {"op": "choose_option", "player": "$controller", FIELD: 1}


def uses_instruction(effect):
    return isinstance(effect, Mapping) and FIELD in effect


def program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(
        uses_instruction(effect) for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(instruction())
            or type(program.effects[0].get(FIELD)) is not int
            or program.cost_schema is not None or program.target_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None or program.handlers
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("The hand surplus choice requires its original untargeted source entry")
    return DEPENDENCIES


def bind(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    dependencies = program_dependencies(program) if program is not None else ()
    context = item.context
    if (not dependencies or not host.semantic_program_is_current_trusted(program)
            or not set(dependencies) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(instruction()) or item.targets
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or context.get("currently_resolving") is not True or context.get("event") != "permanent.enter"
            or type(context.get("card_object_identity")) is not str
            or context["card_object_identity"] != context.get("source_logical_object_id")
            or item.controller not in host.active_seats):
        raise ValueError("The hand surplus choice requires its resolving source-entry occurrence")
    actor = item.controller
    players = host.state.players
    opponents = tuple(seat for seat in host.active_seats if seat != actor)
    if not opponents:
        return None
    counts = native.chosen_opponent_hand_surpluses(
        len(players[actor].zones["hand"]),
        [(seat, len(players[seat].zones["hand"])) for seat in opponents],
    )
    return {
        "op": "choose_option", "player": actor, FIELD: 1, "prompt": "Choose an opponent.",
        "options": [{"id": seat, "label": seat} for seat in opponents],
        "then_by_choice": {
            seat: ([{"op": "draw", "player": actor, "count": count, "private": True}] if count else [])
            for seat, count in counts
        },
    }
