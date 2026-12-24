"""Closed Oracle keyword grammar; these values do not grant runtime trust."""
from __future__ import annotations

from . import regex_working_set as re

from ..champion_model import ChampionSpec
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..object_query import ObjectDescription


def champion_spec(text):
    match = re.fullmatch(r'Champion (?:a|an) (?P<subject>[A-Za-z]+(?: or [A-Za-z]+)?)', text.strip(), re.I)
    if match is None:
        return None
    subject = match['subject'].casefold()
    if subject == 'creature':
        query = ObjectQuerySpec(types_all=('creature',))
    else:
        values = tuple(canonical_creature_subtype(word) for word in subject.split(' or '))
        if any(value is None for value in values) or len(set(values)) != len(values):
            return None
        query = ObjectQuerySpec(subtypes_any=values)
    return ChampionSpec(ObjectDescription(query).query)
