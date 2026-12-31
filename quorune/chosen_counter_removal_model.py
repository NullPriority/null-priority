"""Closed instructions to choose existing counters at resolution."""
from collections.abc import Mapping
from dataclasses import dataclass

from .continuous_effect_values import ContinuousObjectIdentity
from .counter_snapshot import permanent_counter_snapshot
from .replacement.immutable import FrozenMap

CHOSEN_COUNTER_REMOVAL_OPERATION = 'remove_chosen_counter'
CHOSEN_COUNTER_REMOVAL_CAPABILITY = 'counter.removal.chosen_kind'
CHOSEN_COUNTER_REMOVAL_MECHANIC = 'chosen-counter-removal'
CHOSEN_COUNTER_REMOVAL_TEMPLATE = 'chosen-counter-removal-v1'
CHOSEN_COUNTER_REMOVAL_FIELDS = frozenset({'op', 'schema_version', 'card', 'source'})
CHOSEN_COUNTER_QUANTITIES_CAPABILITY = "counter.removal.chosen_bounded_quantities"
CHOSEN_COUNTER_QUANTITIES_TEMPLATE = "chosen-counter-removal-quantities-v2"
CHOSEN_COUNTER_QUANTITIES_VERSION = 2
CHOSEN_COUNTER_QUANTITIES_MAXIMUM = 3
CHOSEN_COUNTER_QUANTITIES_FIELDS = CHOSEN_COUNTER_REMOVAL_FIELDS | {"maximum"}


@dataclass(frozen=True, slots=True)
class ChosenCounterRemovalSpec:
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version not in (1, CHOSEN_COUNTER_QUANTITIES_VERSION):
            raise ValueError("Chosen counter removal requires an explicit supported version")

    def instruction(self):
        return {
            'op': CHOSEN_COUNTER_REMOVAL_OPERATION, 'schema_version': self.schema_version,
            'card': '$target.0', 'source': '$source',
            **({"maximum": CHOSEN_COUNTER_QUANTITIES_MAXIMUM}
               if self.schema_version == CHOSEN_COUNTER_QUANTITIES_VERSION else {}),
        }

    @classmethod
    def decode(cls, effect, *, materialized=False):
        if not isinstance(effect, Mapping) or effect.get('op') != CHOSEN_COUNTER_REMOVAL_OPERATION:
            raise ValueError('Chosen counter removal fields are closed')
        version = cls(effect.get('schema_version')).schema_version
        if version == CHOSEN_COUNTER_QUANTITIES_VERSION:
            if (set(effect) != CHOSEN_COUNTER_QUANTITIES_FIELDS
                    or type(effect.get("maximum")) is not int
                    or effect["maximum"] != CHOSEN_COUNTER_QUANTITIES_MAXIMUM):
                raise ValueError("Chosen counter quantities require the exact capped instruction")
        elif set(effect) != CHOSEN_COUNTER_REMOVAL_FIELDS:
            raise ValueError('Chosen counter removal fields are closed')
        if materialized:
            for key in ('card', 'source'):
                if effect[key] is not None and (type(effect[key]) is not str or not effect[key]
                                               or effect[key].startswith('$')):
                    raise ValueError('Chosen counter removal references must already be materialized')
        elif effect['card'] != '$target.0' or effect['source'] != '$source':
            raise ValueError('Chosen counter removal retains the original target and source')
        return effect['card'], effect['source']


@dataclass(frozen=True, slots=True)
class RemoveCounterBatchIntent:
    actor: str
    object_ref: str
    target: ContinuousObjectIdentity
    amounts: FrozenMap
    source_ref: str | None

    def __post_init__(self) -> None:
        if (any(type(value) is not str or not value for value in (self.actor, self.object_ref))
                or not isinstance(self.target, ContinuousObjectIdentity)
                or self.source_ref is not None and (type(self.source_ref) is not str or not self.source_ref)
                or not isinstance(self.amounts, FrozenMap) or not self.amounts
                or permanent_counter_snapshot(self.amounts) != self.amounts):
            raise ValueError("A counter removal batch requires one original permanent and exact positive quantities")
