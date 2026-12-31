from __future__ import annotations

"""A proved single event object can be a dealer without becoming the ability source."""

from collections.abc import Mapping
from dataclasses import dataclass
from .native_rules import native
event_damage_source_events = native.event_damage_source_events
native_event_damage_information_fields = native.native_event_damage_information_fields
native_validate_event_damage_information = native.native_validate_event_damage_information
native_validate_event_damage_reference = native.native_validate_event_damage_reference
native_attack_dealer_v3_fields = native.native_attack_dealer_v3_fields
native_validate_attack_dealer_v3 = native.native_validate_attack_dealer_v3
from .attack_recipient_model import AttackRecipient
from .damage_source import DamageSourceSnapshot
from .replacement.immutable import thaw_value

EVENT_DAMAGE_SOURCE_KIND = 'event_damage_source'
EVENT_DAMAGE_SOURCE_CONTEXT = 'event_damage_source_information'
EVENT_DAMAGE_SOURCE_CAPABILITY = 'damage.source.event_object_current_or_lki'
EVENT_DAMAGE_SOURCE_EVENTS = frozenset(event_damage_source_events())


@dataclass(frozen=True, slots=True)
class EventDamageSourceReference:
    event: str
    schema_version: int = 1
    kind: str = EVENT_DAMAGE_SOURCE_KIND

    def __post_init__(self):
        native_validate_event_damage_reference(self.event, self.schema_version, self.kind)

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
    dealer_power: int | None = None
    attack_recipient: AttackRecipient | None = None

    def __post_init__(self):
        EventDamageSourceReference(self.event)
        snapshot = self.source_snapshot
        if not isinstance(snapshot, DamageSourceSnapshot):
            raise ValueError('Event damage source information requires its original battlefield incarnation')
        version = self.schema_version
        if version == 3:
            native_validate_attack_dealer_v3(self.event, version, self.dealer_power)
            if self.attack_recipient is not None and not isinstance(self.attack_recipient, AttackRecipient):
                raise ValueError('Attack dealer data requires a typed observed recipient')
            version = 1
        elif self.dealer_power is not None or self.attack_recipient is not None:
            raise ValueError('Legacy damage dealer information cannot carry an attack recipient or power')
        native_validate_event_damage_information(
            self.event, snapshot.zone, snapshot.object_id, snapshot.logical_object_id, version,
            self.event_id, self.received_amount, self.dealt_amount, self.damaged_player, self.dealer_toughness,
        )

    def to_dict(self):
        fields = _information_fields(self.event, self.schema_version)
        replacements = {'source_snapshot': self.source_snapshot.to_dict()}
        if self.schema_version == 3:
            replacements['attack_recipient'] = self.attack_recipient.to_dict() if self.attack_recipient is not None else None
        return {field: replacements[field] if field in replacements else getattr(self, field) for field in fields}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError('Event damage source information fields are closed')
        fields = _information_fields(value.get('event'), value.get('schema_version'))
        if set(value) != set(fields):
            raise ValueError('Event damage source information fields are closed')
        raw = {**thaw_value(value)}
        raw['source_snapshot'] = DamageSourceSnapshot.from_dict(raw['source_snapshot'])
        if raw.get('attack_recipient') is not None:
            raw['attack_recipient'] = AttackRecipient.from_dict(raw['attack_recipient'])
        return cls(**raw)


def _information_fields(event, version):
    if type(version) is int and version == 3:
        return native_attack_dealer_v3_fields()
    return native_event_damage_information_fields(event, version)
