"""Bind the second nonland untap to a live attacker of the original defender."""

from dataclasses import replace

from ..affected_permanents import PermanentControllerRelation, target_opponent_nonland_snapshot_spec
from ..attack_batch_model import (
    ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_CAPABILITY, DIRECT_PLAYER_ATTACK_EVENT,
    direct_player_attack_condition,
)
from ..object_predicate import object_query_capabilities
from ..replacement.immutable import thaw_value

FIELD = "enchanted_player_attack_untap_version"
CAPABILITY = "trigger.effect.enchanted_player_attack_untap"
NONLANDS = replace(target_opponent_nonland_snapshot_spec("$target.0"),
                   controller_relation=PermanentControllerRelation.ACTOR, target_controller=None)
DEPENDENCIES = (
    CAPABILITY, DIRECT_PLAYER_ATTACK_CAPABILITY, "trigger.event.normalized_public_action",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "permanent.tap_state.fixed_set",
    *object_query_capabilities(NONLANDS.query),
)


def _untap(spec):
    return {"op": "set_public_tap_state", "source": "$source", "set": spec.to_dict(), "tapped": False}


def untap_effects():
    return _untap(NONLANDS), {"op": "set_public_tap_state", FIELD: 1}


def untap_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .effect_shape_walkers import contains_nested_key

    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if ((program.event, program.active_zone) != (DIRECT_PLAYER_ATTACK_EVENT, "battlefield")
            or thaw_value(program.event_condition) != direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or tuple(thaw_value(effect) for effect in program.effects) != untap_effects()
            or program.effects[0]["tapped"] is not False
            or program.effects[0]["set"]["exclude_source"] is not False
            or type(program.effects[1][FIELD]) is not int):
        raise ValueError("Nonland untaps require the original direct-player attack instructions")
    return DEPENDENCIES


def bind_attacking_opponent_untap(host, item, effect):
    if FIELD not in effect:
        return effect
    from .attack_batches import resolving_attacking_opponent

    attacker = resolving_attacking_opponent(host, item, effect, FIELD, untap_effects()[1], untap_program_dependencies)
    if attacker is None:
        return None
    return _untap(target_opponent_nonland_snapshot_spec(attacker))
