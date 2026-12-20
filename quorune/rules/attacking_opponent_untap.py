"""Bind the second nonland untap to a live attacker of the original defender."""

from dataclasses import replace

from ..affected_permanents import PermanentControllerRelation, target_opponent_nonland_snapshot_spec
from ..attack_batch_model import DIRECT_PLAYER_ATTACK_CAPABILITY
from ..object_predicate import object_query_capabilities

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
    from .rdup_3_common import attached_player_attack_program_dependencies

    return attached_player_attack_program_dependencies(
        program,
        capability=CAPABILITY,
        field=FIELD,
        expected_effects=untap_effects(),
        first_effect_check=lambda eff: eff["tapped"] is False and eff["set"]["exclude_source"] is False,
        dependencies=DEPENDENCIES,
        error_message="Nonland untaps require the original direct-player attack instructions",
    )


def bind_attacking_opponent_untap(host, item, effect):
    if FIELD not in effect:
        return effect
    from .attack_batches import resolving_attacking_opponent

    attacker = resolving_attacking_opponent(host, item, effect, FIELD, untap_effects()[1], untap_program_dependencies)
    if attacker is None:
        return None
    return _untap(target_opponent_nonland_snapshot_spec(attacker))
