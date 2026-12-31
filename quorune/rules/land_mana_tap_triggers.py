"""Closed ordinary stack triggers for a qualified land mana activation."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import thaw_value
from ..triggered_mana_model import LAND_MANA_TAP_EVENT, land_mana_tap_damage_effect
from ..util import stable_json


COVERAGE = "qualified-land-mana-tap"
TEMPLATES = {
    "island_damage": "island-mana-tap-player-damage-v1",
    "mountain_life": "opposing-mountain-mana-tap-optional-life-v1",
    "remove_counter": "controlled-land-mana-tap-source-counter-removal-v1",
    "off_turn_destroy": "off-turn-land-mana-tap-destroy-v1",
}


def coverage(kind):
    return (
        CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_typed_event_effect_trigger", COVERAGE, kind,
        *(("intervening_condition",) if kind == "off_turn_destroy" else ()),
    )


def land_tap_off_turn(state, player):
    """CR 805.4 and 805.4a. Every participant in a shared turn is taking that turn."""
    from .team_combat import TeamCombat

    anchor = state.active_player
    if (type(player) is not str or player not in state.players
            or type(anchor) is not str or anchor not in state.players):
        return False
    return player not in TeamCombat.turn_members(state, anchor)


def land_mana_tap_trigger(kind):
    """Return the occurrence, its complete result and the independent effect owners."""
    if kind == "island_damage":
        from .event_player_result_shapes import (
            EVENT_PLAYER_DAMAGE_MECHANIC, EVENT_PLAYER_RESULT_MECHANIC,
            fixed_event_player_damage_node_capabilities,
        )

        condition = {"field": "land_island", "op": "eq", "value": True}
        effect = land_mana_tap_damage_effect()
        owners = fixed_event_player_damage_node_capabilities(
            effects=(effect,), target_schema=None,
            mechanic_ids=(EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC),
        )
    elif kind == "mountain_life":
        condition = {"all": [
            {"field": "land_mountain", "op": "eq", "value": True},
            {"field": "player_is_source_opponent", "op": "eq", "value": True},
        ]}
        effect = {"op": "offer_optional_effect", "player": "$controller", "effects": [
            {"op": "life", "player": "$controller", "delta": 1},
        ]}
        owners = ("effect.choice.optional_fixed", "life.change.effect")
    elif kind == "remove_counter":
        from .counter_removal_capabilities import fixed_counter_removal_node_capabilities

        condition = {"field": "player", "op": "eq", "value": "$source.controller"}
        effect = {"op": "remove_counters", "card": "$source.zone_object", "source": "$source",
                  "counter": "+1/+1", "amount": 1}
        owners = fixed_counter_removal_node_capabilities(
            effects=(effect,), target_schema=None, mechanic_ids=("cr-122-counters",),
        )
    elif kind == "off_turn_destroy":
        condition = {"field": "land_tap_off_turn", "op": "eq", "value": True}
        effect = {"op": "destroy", "card": "$event.permanent_object"}
        owners = ("permanent.destroy.effect", "resolution.event_object.fixed_result")
    else:
        raise ValueError("Unknown ordinary land mana trigger")
    if not owners:
        raise ValueError("Land mana tap result lacks a typed effect owner")
    return TEMPLATES[kind], condition, (effect,), (
        "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap", *owners,
    )


def runtime_dependencies(program):
    """Reject crossed roles, malformed scalar types and lost intervening conditions."""
    template = (getattr(program, "provenance", None) or {}).get("template_id")
    if COVERAGE not in getattr(program, "coverage", ()) and template not in TEMPLATES.values():
        return ()
    roles = set(TEMPLATES).intersection(program.coverage)
    if len(roles) != 1:
        raise ValueError("Expected one land mana trigger role")
    kind, = roles
    expected, condition, effects, owners = land_mana_tap_trigger(kind)
    if (program.event != LAND_MANA_TAP_EVENT or program.active_zone != "battlefield"
            or not program.ability_id.startswith("trigger:") or template != expected
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or program.destination is not None
            or not set(coverage(kind)).issubset(program.coverage)
            or ("intervening_condition" in program.coverage) != (kind == "off_turn_destroy")
            or "one_or_more_event_batch" in program.coverage
            or stable_json(thaw_value(program.event_condition)) != stable_json(condition)
            or stable_json(thaw_value(program.effects)) != stable_json(effects)):
        raise ValueError("Expected the original land mana tap, its exact condition and one untargeted result")
    return owners
