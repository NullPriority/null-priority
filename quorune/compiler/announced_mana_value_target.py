"""Announced mana-value template adapters for the existing compiler callbacks."""
from __future__ import annotations

from _quorune_rules_native import AnnouncedManaValueTargetCompiler


_TEMPLATE_PREFIX = "announced-mana-value-target-v1+"


def prepare_announced_target_spell_rows(rows, mana_cost):
    return AnnouncedManaValueTargetCompiler.merge_rows(rows, mana_cost)


def announced_mana_value_target_template(text: str, *, has_cast_x: bool):
    return AnnouncedManaValueTargetCompiler.cast(text, has_cast_x)


def announced_activation_mana_value_target_template(ability, text: str):
    return AnnouncedManaValueTargetCompiler.activated(ability, text)


def announced_target_spell_compiler(fallback, *, distinct_graveyard_only=False):
    def compile_spell(text: str, **context):
        selected = (AnnouncedManaValueTargetCompiler.distinct(text) if distinct_graveyard_only
                    else announced_mana_value_target_template(text, has_cast_x=True))
        return selected or fallback(text, **context)
    return compile_spell


def closed_announced_mana_value_target_program(program, *, body_is_closed):
    return AnnouncedManaValueTargetCompiler.is_closed(program, body_is_closed)
