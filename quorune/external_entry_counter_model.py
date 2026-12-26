from __future__ import annotations

"""Immutable source semantics for an external entry-counter replacement."""

from dataclasses import dataclass
from typing import Mapping
from .native_rules import native
native_external_entry_wire = native.native_external_entry_wire
native_validate_external_entry_counter = native.native_validate_external_entry_counter
from .creature_subtypes import canonical_creature_subtype

EXTERNAL_ENTRY_COUNTER_CAPABILITY='counter.producer.external_additional_entry'
EXTERNAL_ENTRY_COUNTER_HANDLER='replacement.zone.external-entry-counter.v1'
EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER = "replacement.zone.external-chosen-subtype-entry-counter.v2"
EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_chosen_creature_type_entry"
EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER = "replacement.zone.external-nontoken-entry-counter.v3"
EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_nontoken_creature_entry"
EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_HANDLER = "replacement.zone.external-nontoken-death-count-entry-counter.v4"
EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_nontoken_controller_death_entry"
EXTERNAL_DEATH_COUNT_AMOUNT = "controller_creature_deaths_this_turn"
EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER = "replacement.zone.external-subtype-count-entry-counter.v5"
EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY = "counter.producer.external_controlled_subtype_count_entry"
EXTERNAL_SUBTYPE_COUNT_AMOUNT = "controlled_subtype_already_present"
EXTERNAL_SUBTYPE_ONLY_ENTRY_COUNTER_VERSION = 2
EXTERNAL_COLORLESS_FIXED_TWO_VERSION = 3
EXTERNAL_PLANESWALKER_LOYALTY_VERSION = 4
EXTERNAL_COLORLESS_COLORS = ("W", "U", "B", "R", "G")
EXTERNAL_ENTRY_COUNTER_HANDLER_IDS = frozenset({
    EXTERNAL_ENTRY_COUNTER_HANDLER, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER,
    EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER, EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_HANDLER,
    EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER,
})


@dataclass(frozen=True,slots=True)
class ExternalEntryCounterSpec:
    amount_source: str='fixed_one'
    required_subtype: str | None=None
    excluded_subtype: str | None=None
    add_mutant: bool=False
    schema_version: int=1

    def __post_init__(self):
        native_validate_external_entry_counter(self.amount_source, self.required_subtype, self.excluded_subtype,
                                               self.add_mutant, self.schema_version, canonical_creature_subtype)

    def to_dict(self):
        return native_external_entry_wire(self.amount_source, self.required_subtype, self.excluded_subtype,
                                          self.add_mutant, self.schema_version)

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

    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.object_id,self.logical_object_id,self.controller)) or type(self.amount) is not int:
            raise ValueError('External entry counters require a sealed source identity and integer quantity')
        if self.chosen_creature_type is not None:
            from .creature_subtypes import canonical_creature_subtype

            if (type(self.chosen_creature_type) is not str
                    or canonical_creature_subtype(self.chosen_creature_type) != self.chosen_creature_type):
                raise ValueError("External entry counters require a canonical retained creature subtype")

    @property
    def nonnegative_amount(self):return max(0,self.amount)
