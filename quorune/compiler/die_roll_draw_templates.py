from __future__ import annotations

"""Bind a single d20 draw followed by one independent cleanup-rule grant."""

from ..rules.die_roll_draw import (
    HAND_COUNT_TEMPLATE, MECHANIC, controller_hand_count_draw_and_size_instructions, die_draw_hand_size_instructions,
)
from . import regex_working_set as re


def combat_die_token_count_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.die_roll_token_count import MECHANIC, SOURCE_COMBAT_PLAYER_CONDITION, TEMPLATE, die_token_count_effect
    from .token_templates import fixed_token_creation_effect_template

    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION):
        return None
    match = re.fullmatch(
        r"Roll a d20\. (?:You )?create a number of (?P<before>[^.]+) tokens(?P<after> with [^.]+)? equal to the result\.",
        " ".join(body.split()), re.I,
    )
    if match is None:
        return None
    token = fixed_token_creation_effect_template(f"Create one {match['before']} token{match['after'] or ''}.")
    if (token is None or token.target_schema is not None or type(token.effect.get("quantity")) is not int
            or token.effect["quantity"] != 1):
        return None
    return TEMPLATE, (die_token_count_effect(token.effect),), None, (MECHANIC, *token.mechanics)

def combat_die_graveyard_reanimation_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.rolled_graveyard_reanimation import (
        MECHANIC, SOURCE_COMBAT_PLAYER_CONDITION, TEMPLATE, die_graveyard_reanimation_effect,
    )

    printed = (
        "roll a d20. when you do, put any number of target creature cards with total mana value x or less "
        "from graveyards onto the battlefield under your control, where x is the result."
    )
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or FrozenMap(binding.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION
            or body != binding.body or " ".join(body.split()).casefold() != printed):
        return None
    return TEMPLATE, (die_graveyard_reanimation_effect(),), None, (MECHANIC,)


_ROLLED_CREATURE_COUNTERS = re.compile(
    r"Roll a d20\. When you do, put X \+1/\+1 counters on each of up to "
    r"(?:(?P<one>one) target creature|two target creatures), (?:where X is|with X equal to) the result\.",
    re.IGNORECASE,
)


def combat_die_reflexive_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.rolled_graveyard_reanimation import (
        ROLLED_COUNTER_MECHANIC, ROLLED_COUNTER_TEMPLATE, SOURCE_COMBAT_PLAYER_CONDITION,
        rolled_creature_counter_effect,
    )

    counters = _ROLLED_CREATURE_COUNTERS.fullmatch(" ".join(body.split()))
    if counters is None:
        return combat_die_graveyard_reanimation_result(binding, body)
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION):
        return None
    maximum = 1 if counters["one"] is not None else 2
    return ROLLED_COUNTER_TEMPLATE, (rolled_creature_counter_effect(maximum),), None, (ROLLED_COUNTER_MECHANIC,)


_BODY = re.compile(
    r"Roll a d20\. Draw (?:a number of )?cards equal to the result\. "
    r"You have no maximum hand size for the rest of the game\.", re.IGNORECASE,
)


_HAND_COUNT = re.compile(
    r"Draw cards equal to the number of cards in your hand plus one\. "
    r"You have no maximum hand size for the rest of the game\.", re.IGNORECASE,
)


def controller_hand_count_draw_and_size_template(text):
    if _HAND_COUNT.fullmatch(" ".join(text.split())) is None:
        return None
    return HAND_COUNT_TEMPLATE, controller_hand_count_draw_and_size_instructions(), None, ("public-query-effect-amount",)


def combat_die_draw_hand_size_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or body != binding.body or _BODY.fullmatch(" ".join(body.split())) is None):
        return None
    return "single-d20-draw-game-hand-size-v1", die_draw_hand_size_instructions(), None, (MECHANIC,)


def equipped_attack_die_result(binding, body):
    from ..rules.equipped_attack_die import ATTACK_CONDITION, ATTACK_EVENT, MECHANICS, equipped_attack_die_effects
    from ..replacement.immutable import FrozenMap

    text = (
        "roll a six-sided die. that creature gets +x/+0 until end of turn, where x is the result. "
        "then if it has the greatest power or is tied for greatest power among creatures on the battlefield, draw a card."
    )
    if ((binding.event.value, binding.variant, binding.active_zone) != (ATTACK_EVENT, "equipped_creature_attacks", "battlefield")
            or FrozenMap(binding.event_condition or {}) != ATTACK_CONDITION
            or body != binding.body or " ".join(body.split()).casefold() != text):
        return None
    return "equipped-attack-d6-growth-and-draw-v1", equipped_attack_die_effects(), None, MECHANICS
