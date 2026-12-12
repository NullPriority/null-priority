from __future__ import annotations

"""Closed production grammar for fixed-output mana with typed spend rules."""

from .mana_spend_rules import (
    CREATURE_ENTRY_COUNTER_MANA_RESTRICTION, DRAGON_LIFE_GAIN_MANA_RESTRICTION, ManaSpendRule, ManaSpendRuleKind,
)
from .native_rules import native


_TAILS = {
    "spend this mana only to cast a multicolored spell": ManaSpendRuleKind.MULTICOLORED_SPELL,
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


def fixed_mana_spend_rule_template(effect_text):
    output, separator, tail = effect_text.partition(". ")
    if not separator:
        return None
    if output.casefold() == "add {g}" and native.is_dragon_cast_life_gain_mana_tail(tail):
        return output + ".", DRAGON_LIFE_GAIN_MANA_RESTRICTION
    if (output.casefold() == "add one mana of any color"
            and native.is_creature_entry_counter_mana_tail(tail)):
        return output + ".", CREATURE_ENTRY_COUNTER_MANA_RESTRICTION
    kind = _TAILS.get(tail.casefold().replace("’", "'").removesuffix("."))
    return (output + ".", ManaSpendRule(kind).encode()) if kind is not None else None
