from __future__ import annotations

"""Closed production grammar for fixed-output mana with typed spend rules."""

import re

from .mana_spend_rules import DRAGON_CAST_LIFE_SPEND_RULE, ManaSpendRule, ManaSpendRuleKind


_TAILS = {
    "spend this mana only to cast spells from exile": ManaSpendRuleKind.CAST_FROM_EXILE,
    "spend this mana only to cast creature spells or activate abilities of creatures": ManaSpendRuleKind.CREATURE_SPELL_OR_BATTLEFIELD_ABILITY,
    "spend this mana only to cast a creature spell of the chosen type": ManaSpendRuleKind.CHOSEN_CREATURE,
    "spend this mana only to cast a creature spell of the chosen type or activate an ability of a creature source of the chosen type": ManaSpendRuleKind.CHOSEN_CREATURE_OR_ABILITY,
    "spend this mana only to cast a creature spell of the chosen type or a legendary creature spell": ManaSpendRuleKind.CHOSEN_OR_LEGENDARY_CREATURE,
    "spend this mana only to cast a creature spell of the chosen type, and that spell can't be countered": ManaSpendRuleKind.CHOSEN_CREATURE_UNCOUNTERABLE,
    "if that mana is spent on an instant or sorcery spell, that spell can't be countered": ManaSpendRuleKind.INSTANT_OR_SORCERY_UNCOUNTERABLE,
    "spend this mana only to cast a spell of the chosen type or activate an ability of a source of the chosen type": ManaSpendRuleKind.CHOSEN_SUBTYPE_SPELL_OR_ABILITY,
    "if that mana is spent on a creature spell, it gains haste": ManaSpendRuleKind.CREATURE_HASTE,
    "if that mana is spent on a creature spell, it gains haste until end of turn": ManaSpendRuleKind.CREATURE_TEMPORARY_HASTE,
    "if any of that mana is spent on a creature spell, it gains haste until end of turn": ManaSpendRuleKind.CREATURE_TEMPORARY_HASTE,
    "if that mana is spent on a dragon creature spell, it gains haste until end of turn": ManaSpendRuleKind.DRAGON_CREATURE_TEMPORARY_HASTE,
}


_COPY_MANA_OUTPUT = re.compile(r"Add (?P<symbol>\{[WUBRG]\})", re.I)
_COPY_MANA_CAST = re.compile(
    r"(?:When|Whenever) (?:(?:this|that) mana is spent|you spend (?:this|that) mana) to cast "
    r"(?P<spell>[^.,]+), copy (?:it|that spell)", re.I,
)
_COPY_MANA_TARGETS = re.compile(
    r"You may (?:choose|select) new targets for (?:the|that) copy", re.I,
)
_RED_INSTANT_OR_SORCERY = frozenset((
    "a red instant or sorcery spell",
    "an instant or sorcery spell that's red",
))


def fixed_red_spell_copy_output(effect_text):
    """Recognize fixed production, the paid cast predicate, and independent retargeting."""
    parts = " ".join(effect_text.strip().replace("’", "'").split()).removesuffix(".").split(". ")
    if len(parts) == 2:
        output, joined = parts
        parts = [output, *re.split(r" and (?=you may )", joined, maxsplit=1, flags=re.I)]
    if len(parts) != 3:
        return None
    output, cast, targets = parts
    mana = _COPY_MANA_OUTPUT.fullmatch(output)
    paid_cast = _COPY_MANA_CAST.fullmatch(cast)
    if (
        mana is None or mana["symbol"].upper() != "{R}" or paid_cast is None
        or paid_cast["spell"].casefold() not in _RED_INSTANT_OR_SORCERY
        or _COPY_MANA_TARGETS.fullmatch(targets) is None
    ):
        return None
    return "Add {R}."


_DRAGON_CAST_LIFE_TAILS = frozenset({
    "when you spend this mana to cast a dragon creature spell, you gain 2 life",
    "when you use this mana to cast a dragon creature spell, gain 2 life",
})


def fixed_mana_spend_rule_template(effect_text):
    if (copy_output := fixed_red_spell_copy_output(effect_text)) is not None:
        return copy_output, ManaSpendRule(ManaSpendRuleKind.RED_SPELL_COPY).encode()
    output, separator, tail = effect_text.partition(". ")
    if not separator:
        return None
    normalized = tail.casefold().replace("’", "'").removesuffix(".")
    if output == "Add {G}" and normalized in _DRAGON_CAST_LIFE_TAILS:
        return output + ".", DRAGON_CAST_LIFE_SPEND_RULE
    kind = _TAILS.get(normalized)
    return (output + ".", ManaSpendRule(kind).encode()) if kind is not None else None
