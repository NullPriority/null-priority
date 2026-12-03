from __future__ import annotations

"""Immutable source semantics for an external entry-counter replacement."""

from dataclasses import dataclass
from typing import Mapping

EXTERNAL_ENTRY_COUNTER_CAPABILITY='counter.producer.external_additional_entry'
EXTERNAL_ENTRY_COUNTER_HANDLER='replacement.zone.external-entry-counter.v1'
EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER = "replacement.zone.external-chosen-subtype-entry-counter.v2"
EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_chosen_creature_type_entry"
EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER = "replacement.zone.external-nontoken-entry-counter.v3"
EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_nontoken_creature_entry"
EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER = "replacement.zone.external-controlled-subtype-count-entry.v4"
EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_controlled_subtype_count_entry"
CONTROLLED_SUBTYPE_COUNT = "controlled_subtype_count"
EXTERNAL_FIXED_BARE_SUBTYPE_ENTRY_COUNTER_HANDLER = "replacement.zone.external-fixed-bare-subtype-entry.v5"
EXTERNAL_FIXED_BARE_SUBTYPE_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_fixed_bare_subtype_entry"
FIXED_BARE_SUBTYPE_ENTRY_COUNTER_SPEC_VERSION = 3
EXTERNAL_ENTRY_COUNTER_HANDLER_IDS = frozenset({
    EXTERNAL_ENTRY_COUNTER_HANDLER, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER,
    EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER, EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER,
    EXTERNAL_FIXED_BARE_SUBTYPE_ENTRY_COUNTER_HANDLER,
})


@dataclass(frozen=True,slots=True)
class ExternalEntryCounterSpec:
    amount_source: str='fixed_one'
    required_subtype: str | None=None
    excluded_subtype: str | None=None
    add_mutant: bool=False
    schema_version: int=1

    def __post_init__(self):
        counted = self.amount_source == CONTROLLED_SUBTYPE_COUNT
        versions = {2} if counted else {1, FIXED_BARE_SUBTYPE_ENTRY_COUNTER_SPEC_VERSION}
        if (type(self.schema_version) is not int or self.schema_version not in versions
                or type(self.amount_source) is not str or self.amount_source not in {
                    'fixed_one', 'source_power', 'source_toughness', 'source_plus_one_counters', CONTROLLED_SUBTYPE_COUNT,
                }
                or type(self.add_mutant) is not bool):
            raise ValueError('External entry-counter amount or version is unsupported')
        for subtype in (self.required_subtype,self.excluded_subtype):
            if subtype is not None:
                from .creature_subtypes import canonical_creature_subtype
                if type(subtype) is not str or canonical_creature_subtype(subtype)!=subtype:
                    raise ValueError('External entry counters require canonical creature subtypes')
        if self.required_subtype is not None and self.excluded_subtype is not None:
            raise ValueError('External entry-counter subtype relations cannot be combined')
        if counted and (self.required_subtype is None or self.excluded_subtype is not None or self.add_mutant):
            raise ValueError("Counted entry counters require one shared positive subtype")
        if self.schema_version == FIXED_BARE_SUBTYPE_ENTRY_COUNTER_SPEC_VERSION and (
            self.amount_source != "fixed_one" or self.required_subtype is None
            or self.excluded_subtype is not None or self.add_mutant
        ):
            raise ValueError("A fixed bare subtype requires one positive subtype and one additional counter")
        if ((self.required_subtype is not None or self.excluded_subtype is not None)
                and self.amount_source not in {'fixed_one', CONTROLLED_SUBTYPE_COUNT}):
            raise ValueError('Qualified external counter amounts require the fixed-one owner')
        if self.add_mutant and (self.amount_source!='source_power' or self.required_subtype is not None or self.excluded_subtype is not None):
            raise ValueError('Mutant entry accompanies the unqualified source-power instruction')

    def to_dict(self):
        return {'schema_version':self.schema_version,'amount_source':self.amount_source,'required_subtype':self.required_subtype,
            'excluded_subtype':self.excluded_subtype,'add_mutant':self.add_mutant}

    @classmethod
    def from_dict(cls,value):
        fields={'schema_version','amount_source','required_subtype','excluded_subtype','add_mutant'}
        if not isinstance(value,Mapping) or set(value)!=fields:
            raise ValueError('External entry-counter fields are incomplete or unknown')
        return cls(**value)


@dataclass(frozen=True,slots=True)
class ExternalEntryCounterSourceSnapshot:
    object_id: str
    logical_object_id: str
    controller: str
    amount: int
    chosen_creature_type: str | None = None
    counted_creature_type: str | None = None

    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.object_id,self.logical_object_id,self.controller)) or type(self.amount) is not int:
            raise ValueError('External entry counters require a sealed source identity and integer quantity')
        if self.counted_creature_type is not None and (self.chosen_creature_type is not None or self.amount < 0):
            raise ValueError("Counted entry counters require one measured nonnegative subtype quantity")
        for subtype in (self.chosen_creature_type, self.counted_creature_type):
            if subtype is None:
                continue
            from .creature_subtypes import canonical_creature_subtype

            if canonical_creature_subtype(subtype) != subtype:
                raise ValueError("External entry counters require a canonical retained creature subtype")

    @property
    def nonnegative_amount(self):return max(0,self.amount)
