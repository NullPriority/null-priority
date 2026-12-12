from __future__ import annotations

"""Retain the exact death-replacement recipient named by a damage instruction."""

from . import regex_working_set as re

from ..damage_death_exile_model import DAMAGE_DEATH_EXILE_FIELD, DAMAGE_DEATH_EXILE_MECHANIC, DamageDeathExileScope
from ..native_rules import native
from ..rules.damage_capability_shapes import damage_death_exile_scope_is_closed


_FOLLOWUP = re.compile(
    r'(?P<body>.+\.) If (?P<subject>that creature(?: or planeswalker)?|(?:a|any) creature dealt damage this way) '
    r'would die this turn, exile it instead\.', re.I,
)

_TARGETED_FOLLOWUP_SCOPES = {
    "that creature": DamageDeathExileScope.TARGET,
    "that creature or planeswalker": DamageDeathExileScope.TARGET_CREATURE_OR_PLANESWALKER,
}


def damage_death_exile_template(text, *, compile_body):
    material = text.strip()
    match = _FOLLOWUP.fullmatch(material)
    if match is not None:
        body = match['body']
        scope = _TARGETED_FOLLOWUP_SCOPES.get(match['subject'].casefold(), DamageDeathExileScope.DEALT_CREATURES)
    else:
        head, separator, tail = material.rpartition('. ')
        if not separator or not native.DestructionShapes.dealt_permanent_death_exile_text(tail):
            return None
        body = head + '.'
        scope = DamageDeathExileScope.DEALT_PERMANENTS
    template, effects, schema, mechanics = compile_body(body)
    if template is None or not effects or effects[0].get('op') not in {'damage', 'damage_fixed_set'}:
        return None
    # These intervening instructions cannot move an affected object before SBA.
    if any(effect.get('op') not in {'mana', 'apply_source_characteristics_until_end_of_turn'} for effect in effects[1:]):
        return None
    damage = {**effects[0], DAMAGE_DEATH_EXILE_FIELD: scope.value}
    if not damage_death_exile_scope_is_closed(damage, schema):
        return None
    return f'damage-death-exile-{template}', (damage, *effects[1:]), schema, (*mechanics, DAMAGE_DEATH_EXILE_MECHANIC)
