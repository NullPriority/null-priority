"""Source-scoped noncopiable Borg entry, without a global type-menu update."""
from dataclasses import dataclass,replace
from collections.abc import Mapping
from ..native_rules import native
native_borg_entry_line = native.native_borg_entry_line
from ..replacement.immutable import FrozenMap
from ..continuous_effect_model import ContinuousEffect,ContinuousEffectDuration,ContinuousEffectOrigin,ContinuousObjectIdentity,ContinuousOperation,Layer
from .entry_subtype_grants import commit_entry_effects, entry_clock
from .entry_enchantment_setting import entry_type_setting
from ..object_predicate import ObjectQuerySpec
from ..type_subtype_vocabulary import correlated_subtypes
FIELD='resolution_borg_assimilation'

@dataclass(frozen=True,slots=True)
class BorgEntrySetting:
    source_ref:str
    def __post_init__(self):
        if type(self.source_ref) is not str or not self.source_ref or self.source_ref.startswith('$'):raise ValueError('Assimilation needs its original resolving source')
    def to_dict(self):return {'schema_version':1,'source_ref':self.source_ref}
    @classmethod
    def from_dict(cls,raw):
        if not isinstance(raw,Mapping) or set(raw)!={'schema_version','source_ref'} or type(raw['schema_version']) is not int or raw['schema_version']!=1:raise ValueError('Assimilation entry setting is closed')
        return cls(raw['source_ref'])

def characteristics(characteristics):
    line=str(characteristics.get('type_line') or '').replace(' – ',' — ')
    from ..characteristic_evaluation import type_parts
    types, subtypes, _ = type_parts(line)
    retained = correlated_subtypes(subtypes, types - {"creature", "kindred"})
    return {**characteristics,'type_line':native_borg_entry_line(line,sorted(retained))}

def plan_entry(plan,setting):
    if not isinstance(setting,BorgEntrySetting) or plan.origin!='exile' or not plan.card.is_card_object:raise ValueError('Assimilation requires an exiled physical card')
    if plan.destination!='battlefield':return plan
    event=plan.prepared_replacement.event
    if entry_type_setting(event) is not None:raise ValueError('Assimilation entry is already bound')
    payload=FrozenMap({**event.payload,FIELD:setting.to_dict()})
    return replace(plan,prepared_replacement=replace(plan.prepared_replacement,event=replace(event,payload=payload)))

def borg_type_operations():
    return (
        ContinuousOperation('add_types', ('Artifact', 'Creature'), field='card_types'),
        ContinuousOperation('set_creature_subtypes', ('borg',)),
    )


def _commit_borg_type_effect(host, card, *, effect_id, source_ref):
    effect = ContinuousEffect(
        effect_id=effect_id,
        source_id=source_ref,
        layer=Layer.TYPE,
        sublayer='4',
        timestamp=entry_clock(host, card) + 1,
        operations=borg_type_operations(),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=('battlefield',)),
        locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
    )
    commit_entry_effects(host, (effect,))
    return effect


def commit_entry(host,card,event):
    setting = entry_type_setting(event)
    if not isinstance(setting, BorgEntrySetting):
        return
    _commit_borg_type_effect(
        host,
        card,
        effect_id=f'assimilation:{setting.source_ref}:{card.logical_object_id}',
        source_ref=setting.source_ref,
    )


def commit_permanent_type_change(host, card, source_ref):
    """Apply CR 701.72a Layer 4 Borg artifact creature type change in place."""
    setting = BorgEntrySetting(source_ref)
    clock = entry_clock(host, card)
    return _commit_borg_type_effect(
        host,
        card,
        effect_id=f'assimilation:permanent:{setting.source_ref}:{card.logical_object_id}:{clock + 1}',
        source_ref=setting.source_ref,
    )
