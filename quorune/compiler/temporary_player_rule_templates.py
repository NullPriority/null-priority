from __future__ import annotations

"""Ordered temporary player-rule productions with independent typed owners."""

from . import regex_working_set as re

from ..replacement.immutable import FrozenMap
from ..rules.turn_creature_target_prohibition import CONTROLLER_SPELL_CAST_CONDITION
from ..turn_creature_target_prohibition_model import (
    TURN_CREATURE_TARGET_PROHIBITION_MECHANIC, turn_creature_target_prohibition_instruction,
)

from ..qualified_hexproof import (
    HEXPROOF_COLORS, TURN_COLOR_SPELL_PROTECTION_MECHANIC, TURN_COLOR_SPELL_PROTECTION_OPERATION,
)
from ..public_history_query_model import OPPONENT_CAST_COLOR_DRAW, SPELL_COLOR_HISTORY_FIELD
from ..target_source import (
    TURN_SPELL_SOURCE_COLOR_PROTECTION_MECHANIC, TURN_SPELL_SOURCE_COLOR_PROTECTION_OPERATION,
)

from ..rules.cast_cascade_grants import CAST_CASCADE_MECHANIC, CAST_CASCADE_OPERATION, CastCascadeScope
from ..rules.next_cast_counter_protection import (
    NEXT_CAST_PROTECTION_MECHANIC, NEXT_CAST_PROTECTION_OPERATION, NextCastProtectionScope,
)
from ..rules.next_spell_payment import NEXT_SPELL_PAYMENT_MECHANIC, NEXT_SPELL_PAYMENT_OPERATION
from ..rules.temporary_cast_timing import (
    TEMPORARY_CAST_TIMING_FIELD, TEMPORARY_CAST_TIMING_MECHANIC, TEMPORARY_CAST_TIMING_OPERATION,
    TemporaryCastTimingScope,
)
from .temporary_cast_restrictions import temporary_cast_restriction_template
from ..draw_redirect_model import (
    DRAW_REDIRECT_MECHANIC, draw_redirect_instruction, draw_redirect_target_schema,
)
from .library_search_rule_templates import temporary_library_search_prohibition_template


_NEXT_CASCADE = re.compile(
    r"The next (?P<kind>creature|noncreature) spell you cast this turn has cascade\.?", re.I,
)


def _temporary_cascade_template(text):
    material = " ".join(text.split()).rstrip(".")
    match = _NEXT_CASCADE.fullmatch(material)
    if match is not None:
        scopes = (CastCascadeScope(match["kind"].casefold()),)
    elif material.casefold() == "the next instant spell and the next sorcery spell you cast this turn each have cascade":
        scopes = (CastCascadeScope.INSTANT, CastCascadeScope.SORCERY)
    elif material.casefold() == "as you cast spells from your hand this turn, they gain cascade":
        scopes = (CastCascadeScope.HAND,)
    else:
        return None
    effect = {"op": CAST_CASCADE_OPERATION, "schema_version": 1, "player": "$controller",
              "scopes": [scope.value for scope in scopes]}
    return "temporary-cast-cascade-grant-v1", (effect,), None, (CAST_CASCADE_MECHANIC,)


_NEXT_CAST_PROTECTION = re.compile(
    r"The next (?:(?P<kind>creature|instant or sorcery) )?spell you cast this turn can['’]t be countered\.?",
    re.IGNORECASE,
)


def _next_cast_protection_template(text):
    match = _NEXT_CAST_PROTECTION.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    scope = {None: NextCastProtectionScope.ANY, "creature": NextCastProtectionScope.CREATURE,
             "instant or sorcery": NextCastProtectionScope.INSTANT_OR_SORCERY}[
        match["kind"].casefold() if match["kind"] else None]
    effect = {"op": NEXT_CAST_PROTECTION_OPERATION, "schema_version": 1,
              "player": "$controller", "scope": scope.value}
    return "next-cast-counter-protection-v1", (effect,), None, (NEXT_CAST_PROTECTION_MECHANIC,)


_CAST_TIMING_SCOPES = {
    "you may cast spells this turn as though they had flash": TemporaryCastTimingScope.SPELLS,
    "you may cast creature spells this turn as though they had flash": TemporaryCastTimingScope.CREATURE_SPELLS,
    "you may cast sorcery spells this turn as though they had flash": TemporaryCastTimingScope.SORCERY_SPELLS,
    "the next sorcery spell you cast this turn can be cast as though it had flash": TemporaryCastTimingScope.NEXT_SORCERY,
    "the next creature card you play this turn can be played as though it had flash": TemporaryCastTimingScope.NEXT_CREATURE_CARD,
}


def _temporary_cast_timing_template(text):
    material = " ".join(text.casefold().split()).removesuffix(" (it can be cast any time you could cast an instant.)")
    material = material.removesuffix(".")
    if material == "the next spell of the chosen type you cast this turn can be cast as though it had flash":
        from ..rules.temporary_cast_timing import chosen_type_timing_instruction

        return ("temporary-controller-cast-timing-v3", (chosen_type_timing_instruction(),), None,
                (TEMPORARY_CAST_TIMING_MECHANIC,))
    version = 1
    if material == "until your next turn, you may cast sorcery spells as though they had flash":
        from ..rules.temporary_cast_timing import NEXT_TURN_SORCERY_TIMING_VERSION

        scope = TemporaryCastTimingScope.SORCERY_SPELLS
        version = NEXT_TURN_SORCERY_TIMING_VERSION
    else:
        scope = _CAST_TIMING_SCOPES.get(material)
    if scope is None:
        return None
    effect = {"op": TEMPORARY_CAST_TIMING_OPERATION, "schema_version": version, "player": "$controller",
              TEMPORARY_CAST_TIMING_FIELD: scope.value}
    return f"temporary-controller-cast-timing-v{version}", (effect,), None, (TEMPORARY_CAST_TIMING_MECHANIC,)


_TURN_LAND_PLAY_ALLOWANCE = re.compile(
    r"You may play (?:(?P<one>an) additional land|(?:up to )?(?P<many>two|three) additional lands) this turn\.?$",
    re.IGNORECASE,
)
_TURN_LIBRARY_TOP_LIFE_PLAY = re.compile(
    r"Until end of turn, you may look at the top card of your library any time and you may play "
    r"cards from the top of your library\. If you cast a spell this way, pay life equal to its mana "
    r"value rather than pay its mana cost\.?",
    re.IGNORECASE,
)


def _temporary_library_top_life_play_template(text):
    from ..rules.library_top_turn_life_play import (
        LIBRARY_TOP_LIFE_PLAY_TURN_MECHANIC, LIBRARY_TOP_LIFE_PLAY_TURN_TEMPLATE,
        library_top_life_play_turn_effect,
    )

    if _TURN_LIBRARY_TOP_LIFE_PLAY.fullmatch(" ".join(text.split())) is None:
        return None
    return (
        LIBRARY_TOP_LIFE_PLAY_TURN_TEMPLATE,
        (library_top_life_play_turn_effect(),),
        None,
        (LIBRARY_TOP_LIFE_PLAY_TURN_MECHANIC,),
    )


def _temporary_land_play_allowance_template(text):
    from ..rules.land_play_permissions import (
        TURN_LAND_PLAY_ALLOWANCE_FIELD, TURN_LAND_PLAY_ALLOWANCE_MECHANIC, TURN_LAND_PLAY_ALLOWANCE_OPERATION,
    )

    match = _TURN_LAND_PLAY_ALLOWANCE.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    amount = 1 if match["one"] else {"two": 2, "three": 3}[match["many"].casefold()]
    effect = {"op": TURN_LAND_PLAY_ALLOWANCE_OPERATION, "schema_version": 1,
              "player": "$controller", TURN_LAND_PLAY_ALLOWANCE_FIELD: amount}
    return "temporary-additional-land-play-v1", (effect,), None, (TURN_LAND_PLAY_ALLOWANCE_MECHANIC,)


_COLOR_NAME = "(?:" + "|".join(HEXPROOF_COLORS) + ")"
_TURN_COLOR_PROTECTION = re.compile(
    rf"Draw a card if an opponent has cast a (?P<cast_first>{_COLOR_NAME}) or "
    rf"(?P<cast_second>{_COLOR_NAME}) spell this turn\. "
    rf"Spells you control can['’]t be countered this turn\. "
    rf"You and permanents you control gain hexproof from (?P<grant_first>{_COLOR_NAME}) "
    rf"and from (?P<grant_second>{_COLOR_NAME}) until end of turn\.?",
    re.IGNORECASE,
)


_SPELL_SOURCE_COLOR_PROTECTION = re.compile(
    rf"Spells you control can['’]t be countered by (?P<counter_first>{_COLOR_NAME}) or "
    rf"(?P<counter_second>{_COLOR_NAME}) spells this turn, and creatures you control can['’]t be "
    rf"the targets of (?P<target_first>{_COLOR_NAME}) or (?P<target_second>{_COLOR_NAME}) spells this turn\.?",
    re.IGNORECASE,
)


def turn_creature_target_prohibition_trigger_template(binding, body):
    expected = "creatures you control can't be the targets of spells or abilities your opponents control this turn."
    normalized = " ".join(body.split()).casefold().replace("\u2019", "'")
    if (normalized != expected or body != binding.body
            or (binding.event.value, binding.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(binding.event_condition or {}) != CONTROLLER_SPELL_CAST_CONDITION):
        return None
    return ("turn-creature-opponent-target-prohibition-v1", (turn_creature_target_prohibition_instruction(),),
            None, (TURN_CREATURE_TARGET_PROHIBITION_MECHANIC,))


def turn_spell_source_color_protection_template(text):
    match = _SPELL_SOURCE_COLOR_PROTECTION.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    counter = {match["counter_first"].casefold(), match["counter_second"].casefold()}
    target = {match["target_first"].casefold(), match["target_second"].casefold()}
    if len(counter) != 2 or counter != target:
        return None
    effect = {"op": TURN_SPELL_SOURCE_COLOR_PROTECTION_OPERATION, "schema_version": 1,
              "player": "$controller", "colors": [color for name, color in HEXPROOF_COLORS.items() if name in counter]}
    return "turn-spell-source-color-protection-v1", (effect,), None, (TURN_SPELL_SOURCE_COLOR_PROTECTION_MECHANIC,)


def turn_color_spell_protection_template(text):
    match = _TURN_COLOR_PROTECTION.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    cast = {match["cast_first"].casefold(), match["cast_second"].casefold()}
    grant = {match["grant_first"].casefold(), match["grant_second"].casefold()}
    if len(cast) != 2 or cast != grant:
        return None
    colors = [color for name, color in HEXPROOF_COLORS.items() if name in cast]
    effects = (
        {"op": OPPONENT_CAST_COLOR_DRAW, "player": "$controller",
         "colors": colors, SPELL_COLOR_HISTORY_FIELD: 1},
        {"op": TURN_COLOR_SPELL_PROTECTION_OPERATION, "player": "$controller",
         "colors": colors, "schema_version": 2},
    )
    return "fixed-turn-counter-and-color-hexproof-v1", effects, None, (TURN_COLOR_SPELL_PROTECTION_MECHANIC,)


def next_personal_turn_protection_template(text):
    from ..rules.next_personal_turn_protection import (
        NEXT_PERSONAL_TURN_PROTECTION_MECHANIC, NEXT_PERSONAL_TURN_PROTECTION_TEMPLATE,
        next_personal_turn_protection_effects,
    )

    material = " ".join(text.casefold().replace("’", "'").split()).removesuffix(".")
    if material != (
        "until your next turn, your life total can't change and you gain protection from everything. "
        "all permanents you control phase out"
    ):
        return None
    return (
        NEXT_PERSONAL_TURN_PROTECTION_TEMPLATE,
        next_personal_turn_protection_effects(), None, (NEXT_PERSONAL_TURN_PROTECTION_MECHANIC,),
    )


def _targeted_opponent_protection_template(text):
    from ..rules.targeted_opponent_protection import MECHANIC, TEMPLATE, effects, opponent_target_schema

    material = " ".join(text.casefold().replace("’", "'").split()).removesuffix(".")
    if material != (
        "choose target opponent. until that player's next turn, they gain protection from everything "
        "and their life total can't change. all nonland permanents they control phase out"
    ):
        return None
    return TEMPLATE, effects(), opponent_target_schema(), (MECHANIC,)


def _temporary_life_total_protection_template(text):
    if not re.fullmatch(
        r"Until end of turn, your life total can['’]t change, and permanents you control "
        r"gain hexproof and indestructible\.?",
        " ".join(text.split()), re.I,
    ):
        return None
    from ..rules.fixed_controller_effect_shapes import temporary_life_total_and_permanent_protection_effects

    return (
        "temporary-controller-life-total-and-permanent-protection-v1",
        temporary_life_total_and_permanent_protection_effects(), None,
        ("cr-119-life", "cr-611-continuous-effects", "hexproof", "indestructible"),
    )


def delayed_spell_cast_template(text):
    from .fixed_stack_spell_copy import next_cast_copy_template
    from .delayed_draw_templates import turn_creature_cast_draw_template

    from ..rules.same_turn_life_gain_loss import template as same_turn_life_gain_loss

    return next_cast_copy_template(text) or turn_creature_cast_draw_template(text) or same_turn_life_gain_loss(text)


def temporary_player_rule_template(text):
    from .all_player_turn_rules import all_player_turn_rules_template
    from .next_draw_replacement_templates import next_draw_replacement_effect_template

    if re.fullmatch(
        r"Until end of turn, if target player would draw a card, instead that player skips that draw and you draw a card\.",
        text.strip(),
        re.I,
    ) is not None:
        return (
            "temporary-target-player-draw-redirect-v1",
            (draw_redirect_instruction(),),
            draw_redirect_target_schema(),
            (DRAW_REDIRECT_MECHANIC, "cr-115-targets"),
        )

    if grant := (all_player_turn_rules_template(text) or next_personal_turn_protection_template(text)
                 or _targeted_opponent_protection_template(text) or _temporary_life_total_protection_template(text)
                 or next_draw_replacement_effect_template(text)
                 or turn_color_spell_protection_template(text) or turn_spell_source_color_protection_template(text)
                 or _temporary_cascade_template(text)
                 or _next_cast_protection_template(text)
                 or delayed_spell_cast_template(text) or _temporary_cast_timing_template(text)
                 or _temporary_land_play_allowance_template(text)
                 or _temporary_library_top_life_play_template(text)):
        return grant
    match = re.fullmatch(r"The next spell you cast this turn has (?P<kind>convoke|improvise)\.?", text.strip(), re.I)
    if match is not None:
        effect = {"op": NEXT_SPELL_PAYMENT_OPERATION, "schema_version": 1, "player": "$controller",
                  "kind": match["kind"].casefold()}
        return "fixed-next-spell-payment-grant-v1", (effect,), None, (NEXT_SPELL_PAYMENT_MECHANIC,)
    return temporary_cast_restriction_template(text) or temporary_library_search_prohibition_template(text)
