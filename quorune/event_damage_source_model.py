from __future__ import annotations

"""A proved single event object can be a dealer without becoming the ability source."""

from collections.abc import Mapping
from dataclasses import dataclass
from .damage_source import DamageSourceSnapshot
from .replacement.immutable import thaw_value

EVENT_DAMAGE_SOURCE_KIND = 'event_damage_source'
EVENT_DAMAGE_SOURCE_CONTEXT = 'event_damage_source_information'
EVENT_DAMAGE_SOURCE_CAPABILITY = 'damage.source.event_object_current_or_lki'
EVENT_DAMAGE_SOURCE_EVENTS = frozenset({'creature.enter', 'permanent.enter', 'creature.attacks', 'permanent.tap',
    'damage.received', 'combat.damage.received', 'damage.dealt'})


@dataclass(frozen=True, slots=True)
class EventDamageSourceReference:
    event: str
    schema_version: int = 1
    kind: str = EVENT_DAMAGE_SOURCE_KIND

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or self.kind != EVENT_DAMAGE_SOURCE_KIND or type(self.event) is not str
                or self.event not in EVENT_DAMAGE_SOURCE_EVENTS):
            raise ValueError('Event damage source requires one proved public occurrence')

    def to_dict(self):
        return {'kind': self.kind, 'schema_version': 1, 'event': self.event}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'kind', 'schema_version', 'event'}:
            raise ValueError('Event damage source reference fields are closed')
        return cls(**value)


@dataclass(frozen=True, slots=True)
class EventDamageSourceInformation:
    event: str
    source_snapshot: DamageSourceSnapshot
    schema_version: int = 1
    event_id: str | None = None
    received_amount: int | None = None
    dealt_amount: int | None = None
    damaged_player: str | None = None
    dealer_toughness: int | None = None

    def __post_init__(self):
        EventDamageSourceReference(self.event)
        if (type(self.schema_version) is not int or self.schema_version not in (1, 2)
                or not isinstance(self.source_snapshot, DamageSourceSnapshot)
                or self.source_snapshot.zone != 'battlefield'
                or not self.source_snapshot.object_id or not self.source_snapshot.logical_object_id
                or self.source_snapshot.logical_object_id.rpartition('@')[0] != self.source_snapshot.object_id):
            raise ValueError('Event damage source information requires its original battlefield incarnation')
        if self.schema_version == 2:
            if self.event != 'damage.dealt' or type(self.dealer_toughness) is not int:
                raise ValueError('Dealer toughness requires its signed battlefield value and dealt event')
        elif self.dealer_toughness is not None:
            raise ValueError('Legacy dealer information cannot contain a toughness result')
        if self.event in {'damage.received', 'combat.damage.received'}:
            if type(self.event_id) is not str or not self.event_id or type(self.received_amount) is not int or self.received_amount <= 0:
                raise ValueError('Received damage dealer requires its sealed positive committed amount and event')
        elif self.event == 'damage.dealt':
            if (type(self.event_id) is not str or not self.event_id or self.received_amount is not None
                    or type(self.dealt_amount) is not int or self.dealt_amount <= 0
                    or type(self.damaged_player) is not str or not self.damaged_player):
                raise ValueError('Dealt damage dealer requires its sealed amount, player and transaction')
        elif self.event_id is not None or self.received_amount is not None:
            raise ValueError('Other dealer events cannot borrow a received damage amount')
        if self.event != 'damage.dealt' and (self.dealt_amount is not None or self.damaged_player is not None):
            raise ValueError('Only the dealt event records its amount and player')

    def to_dict(self):
        value = {'schema_version': self.schema_version, 'event': self.event,
                 'source_snapshot': self.source_snapshot.to_dict(),
            'event_id': self.event_id, 'received_amount': self.received_amount}
        if self.event == 'damage.dealt':
            value.update(dealt_amount=self.dealt_amount, damaged_player=self.damaged_player)
        if self.schema_version == 2:
            value['dealer_toughness'] = self.dealer_toughness
        return value

    @classmethod
    def from_dict(cls, value):
        fields = {'schema_version', 'event', 'source_snapshot', 'event_id', 'received_amount'}
        if isinstance(value, Mapping) and value.get('event') == 'damage.dealt':
            fields.update({'dealt_amount', 'damaged_player'})
            if value.get('schema_version') == 2:
                fields.add('dealer_toughness')
        if not isinstance(value, Mapping) or set(value) != fields:
            raise ValueError('Event damage source information fields are closed')
        raw = thaw_value(value)
        return cls(raw['event'], DamageSourceSnapshot.from_dict(raw['source_snapshot']), raw['schema_version'],
            raw['event_id'], raw['received_amount'], raw.get('dealt_amount'), raw.get('damaged_player'),
            raw.get('dealer_toughness'))
