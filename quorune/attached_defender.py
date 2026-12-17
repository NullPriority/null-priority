"""CR 508.3. A creature attacking a player differs from a player attacking once."""

from .attack_batch_model import (
    ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_EVENT, direct_player_attack_condition,
)

SINGLE = "public_attack_a_creature_enchanted_player"
GROUP = "attacking_player_optional_tap"
TAP = "that attacking player may tap or untap target permanent of their choice."
SINGLE_RESULTS = ("put a +1/+1 counter on it.", "its controller gains 1 life.")


def condition():
    return direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT)


def tap_result():
    from .compiler.tap_state_templates import targeted_tap_state_effect_template

    template = targeted_tap_state_effect_template("You may tap or untap target permanent.")
    choice, = template.effects
    return ("attacking-player-tap-choice-v1", ({**choice, "player": "$context.player"},),
            template.target_schema, template.mechanics)


def is_attacker_choice(program):
    from .replacement.immutable import FrozenMap

    if (program is None or program.event != DIRECT_PLAYER_ATTACK_EVENT
            or program.active_zone != "battlefield" or program.event_condition != condition()
            or program.cost_schema or program.handlers or not program.target_schema):
        return False
    _, effects, target, _ = tap_result()
    return FrozenMap({"effects": program.effects, "target": program.target_schema}) == FrozenMap(
        {"effects": effects, "target": target})
