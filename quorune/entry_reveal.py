from __future__ import annotations

"""Closed intrinsic optional hand reveal before battlefield entry."""

from dataclasses import dataclass
from .object_predicate import ObjectQuerySpec
from .creature_subtypes import canonical_creature_subtype

ENTRY_REVEAL_CAPABILITY = 'zone.entry.reveal_hand_or_tapped'
ENTRY_REVEAL_HANDLER = 'replacement.zone.entry-reveal-hand.v1'
ENTRY_REVEAL_FIELD = 'entry_revealed_hand_card'
_LAND_SUBTYPES = frozenset({'forest','island','mountain','plains','swamp'})


@dataclass(frozen=True,slots=True)
class EntryRevealSpec:
    query: ObjectQuerySpec
    schema_version: int = 1
    unless_controls_subtype: bool = False

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version not in {1,2}
                or type(self.unless_controls_subtype) is not bool
                or self.unless_controls_subtype != (self.schema_version == 2)
                or not isinstance(self.query,ObjectQuerySpec)):
            raise ValueError('Entry reveal requires a typed version-one or version-two hand query')
        q=self.query
        if (q.zones != ('hand',) or q.controller is not None or q.owner != '$actor'
                or q.known_to_actor is not True or not q.subtypes_any
                or len(q.subtypes_any)>2 or any(subtype not in _LAND_SUBTYPES and canonical_creature_subtype(subtype)!=subtype for subtype in q.subtypes_any)):
            raise ValueError('Entry reveal supports a closed hand subtype predicate')
        if self.unless_controls_subtype and (len(q.subtypes_any)!=1 or q.subtypes_any[0] in _LAND_SUBTYPES):
            raise ValueError('Control-exempt entry reveal supports one creature subtype')
        expected=ObjectQuerySpec(zones=('hand',),owner='$actor',known_to_actor=True,subtypes_any=q.subtypes_any)
        if q != expected:raise ValueError('Entry reveal query fields are closed')

    def to_dict(self):
        data={'schema_version':self.schema_version,'query':self.query.to_dict()}
        if self.schema_version == 2:
            data['unless_controls_subtype']=self.unless_controls_subtype
        return data

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or type(value.get('schema_version')) is not int:
            raise ValueError('Entry reveal fields are closed')
        version=value['schema_version']
        if version == 1 and set(value) == {'schema_version','query'}:
            return cls(ObjectQuerySpec.from_dict(value['query']),1,False)
        if version == 2 and set(value) == {'schema_version','query','unless_controls_subtype'}:
            return cls(ObjectQuerySpec.from_dict(value['query']),2,value['unless_controls_subtype'])
        raise ValueError('Entry reveal fields are closed')
