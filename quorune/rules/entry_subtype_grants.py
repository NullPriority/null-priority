from __future__ import annotations

"""Typed noncopiable entry characteristics committed by the effect journal."""

from dataclasses import dataclass, replace
from typing import Mapping
from ..creature_subtypes import canonical_creature_subtype
from ..continuous_effect_model import (ContinuousEffect,ContinuousEffectDuration,ContinuousEffectOrigin,
    ContinuousObjectIdentity,ContinuousOperation,Layer)
from ..continuous_effect_state import commit_continuous_effect
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap


_RESOLUTION_ENTRY_GRANT = "resolution_entry_subtype_grant"


@dataclass(frozen=True,slots=True,order=True)
class EntrySubtypeGrant:
    effect_id: str
    subtype: str
    sequence: int=0
    origin: ContinuousEffectOrigin = ContinuousEffectOrigin.REPLACEMENT

    def __post_init__(self):
        if type(self.effect_id) is not str or not self.effect_id or type(self.subtype) is not str or canonical_creature_subtype(self.subtype)!=self.subtype:
            raise ValueError('Entry subtype grant requires effect identity and canonical creature subtype')
        if type(self.sequence) is not int or self.sequence<0:raise ValueError('Entry subtype sequence must be nonnegative')
        if self.origin is not ContinuousEffectOrigin.REPLACEMENT and self.origin is not ContinuousEffectOrigin.RESOLUTION:
            raise ValueError("Entry subtype grants require a replacement or resolution origin")


@dataclass(frozen=True, slots=True)
class EntryEnchantmentForm:
    source_ref: str

    def __post_init__(self):
        if type(self.source_ref) is not str or not self.source_ref or self.source_ref.startswith("$"):
            raise ValueError("An enchantment entry needs its original resolving source")


def entry_enchantment_form(event):
    from .entry_enchantment_setting import EntryEnchantmentSetting, entry_type_setting

    setting = entry_type_setting(event)
    return EntryEnchantmentForm(setting.source_ref) if isinstance(setting, EntryEnchantmentSetting) else None


def entry_clock(host, card):
    state = host.state
    if card.zone != "battlefield" or state.cards.get(card.object_id) is not card:
        raise ValueError("Entry effects require the live battlefield incarnation")
    clock = state.timestamp_sequence
    if type(clock) is not int or type(card.zone_timestamp) is not int or not 0 <= card.zone_timestamp <= clock:
        raise ValueError("Entry effect clock must include the resulting object timestamp")
    return clock


def commit_entry_effects(host, effects: tuple[ContinuousEffect, ...]):
    """Preflight the entire ordered batch before consuming any CR 613.7n stamps."""
    journal = host.state.continuous_effects
    if journal is None:
        raise ValueError("Entry effects require an available journal")
    seen = {effect.effect_id for effect in journal}
    for effect in effects:
        if effect.effect_id in seen:
            raise ValueError("Duplicate entry effect identity")
        seen.add(effect.effect_id)
    for effect in effects:
        if host._next_zone_timestamp() != effect.timestamp:
            raise ValueError("Entry timestamp changed during commitment")
        commit_continuous_effect(host.state, effect)


def with_resolution_entry_subtype(plan, grant: EntrySubtypeGrant):
    """Prepare a simultaneous CR 611.2e grant after replacement selection."""
    if not isinstance(grant, EntrySubtypeGrant) or grant.origin is not ContinuousEffectOrigin.RESOLUTION:
        raise GameRuleError("A resolving entry subtype requires a typed resolution grant")
    if plan.destination != "battlefield":
        return plan
    event = plan.prepared_replacement.event
    if _RESOLUTION_ENTRY_GRANT in event.payload:
        raise GameRuleError("The entry already has a resolving subtype grant")
    payload = FrozenMap({
        **event.payload,
        _RESOLUTION_ENTRY_GRANT: {
            "effect_id": grant.effect_id, "subtype": grant.subtype, "sequence": grant.sequence,
        },
    })
    prepared = replace(plan.prepared_replacement, event=replace(event, payload=payload))
    return replace(plan, prepared_replacement=prepared)


def _decode_entry_subtype(value, *, origin):
    if not isinstance(value, Mapping) or set(value) != {"effect_id", "subtype", "sequence"}:
        raise ValueError("Entry subtype grants use closed typed fields")
    return EntrySubtypeGrant(**value, origin=origin)


def entry_subtype_grants(event):
    values=event.payload.get('entry_subtype_grants',())
    if not isinstance(values,(list,tuple)):raise ValueError('Entry subtype grants must be an array')
    result = tuple(_decode_entry_subtype(value, origin=ContinuousEffectOrigin.REPLACEMENT) for value in values)
    if _RESOLUTION_ENTRY_GRANT in event.payload:
        return (*result, _decode_entry_subtype(event.payload[_RESOLUTION_ENTRY_GRANT],
            origin=ContinuousEffectOrigin.RESOLUTION))
    return result


def commit_entry_subtype_grants(host,card,grants):
    if not grants:
        return ()
    clock = entry_clock(host, card)
    effects=[]
    for grant in grants:
        if not isinstance(grant,EntrySubtypeGrant):raise ValueError('Entry subtype commit requires typed results')
        effect=ContinuousEffect(effect_id=f'entry-subtype:{grant.effect_id}:{card.logical_object_id}:{grant.sequence}',
            source_id=grant.effect_id,layer=Layer.TYPE,sublayer='4',timestamp=clock + len(effects) + 1,
            operations=(ContinuousOperation('add_types',(grant.subtype.title(),),field='subtypes'),),
            origin=grant.origin,duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=('battlefield',), types_any=(
                ('creature', 'kindred') if grant.origin is ContinuousEffectOrigin.RESOLUTION else ()
            )),
            locked_objects=(ContinuousObjectIdentity(card.object_id,card.logical_object_id),))
        effects.append(effect)
    batch = tuple(effects)
    commit_entry_effects(host, batch)
    return batch
