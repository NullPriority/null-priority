from __future__ import annotations

"""Closed alternative spell characteristics and a prepared permanent's link."""

from collections.abc import Mapping
from dataclasses import dataclass

PREPARATION_CAPABILITY='card.preparation.fixed_entry_spell'
PREPARATION_HANDLER='replacement.zone.prepared-entry.v1'
PREPARATION_RESULT_OPERATION = "prepare_source"
UNPREPARE_SOURCE_OPERATION = "unprepare_source"
PREPARATION_RESULT_MECHANIC = "fixed-source-preparation"
PREPARATION_RESULT_CAPABILITY = "card.preparation.source_result"
PREPARATION_RESULT_RULES = ("400.7", "722.2b", "722.3a", "722.3c")
PREPARE_SPELL_FIELD='_prepare_spell'
PREPARED_FIELD='prepared_designation'
PREPARE_COPY_FIELD='prepared_spell_copy'
PREPARE_ENTRY_FIELD='entry_prepared'


@dataclass(frozen=True,slots=True)
class PrepareSpellSpec:
    oracle_id: str
    face_id: str
    mana_cost: str
    mana_value: int | float
    type_line: str
    colors: tuple[str,...]

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.oracle_id,self.face_id,self.type_line))
                or type(self.mana_cost) is not str or type(self.mana_value) not in (int,float) or self.mana_value<0
                or self.type_line.split(' — ')[0] not in {'Instant','Sorcery'} or type(self.colors) is not tuple
                or any(value not in tuple('WUBRG') for value in self.colors) or len(set(self.colors))!=len(self.colors)):
            raise ValueError('Prepare spell needs closed instant/sorcery alternative characteristics')

    def to_dict(self):return {'schema_version':1,'oracle_id':self.oracle_id,'face_id':self.face_id,'mana_cost':self.mana_cost,
        'mana_value':self.mana_value,'type_line':self.type_line,'colors':list(self.colors)}

    @classmethod
    def from_dict(cls,value):
        if (not isinstance(value,Mapping) or set(value)!={'schema_version','oracle_id','face_id','mana_cost','mana_value','type_line','colors'}
                or type(value['schema_version']) is not int or value['schema_version']!=1 or not isinstance(value['colors'],(list,tuple))):
            raise ValueError('Prepare spell alternative characteristic fields are closed')
        return cls(value['oracle_id'],value['face_id'],value['mana_cost'],value['mana_value'],value['type_line'],tuple(value['colors']))


def preparation_result_spell(effect):
    """Decode the sealed alternative characteristics on a source-only result."""
    if (set(effect) != {"op", "schema_version", "spell"}
            or effect["op"] != PREPARATION_RESULT_OPERATION
            or type(effect["schema_version"]) is not int
            or effect["schema_version"] != 1):
        raise ValueError("Source preparation requires a closed version-one result")
    return PrepareSpellSpec.from_dict(effect["spell"])


def preparation_result_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 1
            or PREPARATION_RESULT_MECHANIC not in mechanic_ids
            or effects[0].get("op") != PREPARATION_RESULT_OPERATION):
        return ()
    try:
        preparation_result_spell(effects[0])
    except (TypeError, ValueError):
        return ()
    return (PREPARATION_RESULT_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class PrepareSourceIntent:
    object_id: str | None
    logical_object_id: str | None


@dataclass(frozen=True, slots=True)
class UnprepareSourceIntent(PrepareSourceIntent):
    """Removal uses the same source binding and never reads a current inset."""

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.object_id, self.logical_object_id)):
            raise ValueError("Unprepare requires a retained permanent incarnation")


@dataclass(frozen=True,slots=True)
class PreparedDesignation:
    source_id: str
    source_ref: str
    source_identity: str
    spell: PrepareSpellSpec
    copy_id: str | None=None
    # Only an observed phase-in without an inset needs an extra persisted state.
    phase_in_without_spell: bool = False

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.source_id,self.source_ref,self.source_identity))
                or not isinstance(self.spell,PrepareSpellSpec) or self.copy_id is not None and (type(self.copy_id) is not str or not self.copy_id)):
            raise ValueError('Prepared designation requires its source incarnation and alternative spell')

        if type(self.phase_in_without_spell) is not bool or self.phase_in_without_spell and self.copy_id is not None:
            raise ValueError("An inset-free phase-in cannot retain a copy")

    def to_dict(self):
        fields = {"schema_version": 1, "source_id": self.source_id, "source_ref": self.source_ref,
                  "source_identity": self.source_identity, "spell": self.spell.to_dict(), "copy_id": self.copy_id}
        if self.phase_in_without_spell:
            fields.update(schema_version=2, phase_in_without_spell=True)
        return fields

    @classmethod
    def from_dict(cls, value):
        fields = {"schema_version", "source_id", "source_ref", "source_identity", "spell", "copy_id"}
        if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int:
            raise ValueError("Prepared designation fields are closed")
        empty = value["schema_version"] == 2
        if empty:
            fields.add("phase_in_without_spell")
        if (value["schema_version"] not in (1, 2) or set(value) != fields
                or empty and value["phase_in_without_spell"] is not True):
            raise ValueError("Prepared designation fields are closed")
        return cls(value["source_id"], value["source_ref"], value["source_identity"],
                   PrepareSpellSpec.from_dict(value["spell"]), value["copy_id"], empty)
