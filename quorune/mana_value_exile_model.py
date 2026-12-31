"""Actual exiled card identities and immutable running mana-value total."""
from collections.abc import Mapping
from dataclasses import dataclass, field

from .native_rules import native
native_mana_value_scan_summary = native.native_mana_value_scan_summary
native_valid_mana_value = native.native_valid_mana_value
from .rules.library_selection import LibrarySelectionObjectIdentity

TOTAL_MANA_EXILE_SCOPE='controller_total_mana_value'
TOTAL_MANA_EXILE_CAPABILITY='library.exile_until_total_mana_value.cast_subset'
TOTAL_MANA_EXILE_MECHANIC='exile-until-total-mana-value-cast'


@dataclass(frozen=True, slots=True)
class ExiledCardManaValue:
    identity: LibrarySelectionObjectIdentity
    mana_value: int

    def __post_init__(self):
        if (not isinstance(self.identity,LibrarySelectionObjectIdentity)
                or not native_valid_mana_value(self.mana_value)):
            raise ValueError('Mana-value scanning requires one actual exile incarnation and nonnegative integral value')

    def to_dict(self):
        return {'identity':self.identity.to_dict(),'mana_value':self.mana_value}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'identity','mana_value'}:
            raise ValueError('Exiled mana-value entry has a closed schema')
        return cls(LibrarySelectionObjectIdentity.from_dict(value['identity']),value['mana_value'])


@dataclass(frozen=True, slots=True)
class ManaValueExileProgress:
    minimum_total: int
    cards: tuple[ExiledCardManaValue,...]=()
    schema_version: int = 1
    _summary: tuple[int, bool] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if not isinstance(self.cards, tuple) or any(not isinstance(card, ExiledCardManaValue) for card in self.cards):
            raise ValueError("Total mana-value scan requires ordered actual exile results")
        # The session owns typed card identities and the record schema. Only immutable scalar
        # facts cross PyO3. Derived values are deliberately excluded from the wire format.
        facts = [(card.identity.object_id, card.mana_value) for card in self.cards]
        summary = native_mana_value_scan_summary(self.minimum_total, self.schema_version, facts)
        object.__setattr__(self, "_summary", summary)

    @property
    def total(self):
        return self._summary[0]

    @property
    def complete(self):
        return self._summary[1]

    def append(self,identity,mana_value):
        if self.complete:raise ValueError('A completed mana-value scan cannot consume another card')
        return ManaValueExileProgress(self.minimum_total,(*self.cards,ExiledCardManaValue(identity,mana_value)))

    def to_dict(self):
        return {'schema_version':1,'minimum_total':self.minimum_total,'cards':[c.to_dict() for c in self.cards]}

    @classmethod
    def from_dict(cls,value):
        if (not isinstance(value,Mapping) or set(value)!={'schema_version','minimum_total','cards'}
                or not isinstance(value['cards'],(list,tuple))):
            raise ValueError('Mana-value scan progress has a closed versioned schema')
        return cls(value['minimum_total'],tuple(ExiledCardManaValue.from_dict(c) for c in value['cards']),value['schema_version'])
