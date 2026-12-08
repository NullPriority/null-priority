"""Source-scoped noncopiable Borg entry, without a global type-menu update."""
from dataclasses import dataclass,replace
from collections.abc import Mapping
from _quorune_rules_native import native_borg_entry_line
from ..replacement.immutable import FrozenMap
from ..continuous_effect_model import ContinuousEffect,ContinuousEffectDuration,ContinuousEffectOrigin,ContinuousObjectIdentity,ContinuousOperation,Layer
from ..continuous_effect_state import commit_continuous_effect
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
    left,_,suffix=line.partition(' — ')
    types=[word.casefold() for word in left.split() if word.casefold() not in {'creature','kindred'}]
    retained=correlated_subtypes(suffix.split(),types)
    return {**characteristics,'type_line':native_borg_entry_line(line,sorted(retained))}

def plan_entry(plan,setting):
    if not isinstance(setting,BorgEntrySetting) or plan.origin!='exile' or not plan.card.is_card_object:raise ValueError('Assimilation requires an exiled physical card')
    if plan.destination!='battlefield':return plan
    event=plan.prepared_replacement.event
    if FIELD in event.payload:raise ValueError('Assimilation entry is already bound')
    payload=FrozenMap({**event.payload,FIELD:setting.to_dict()})
    return replace(plan,prepared_replacement=replace(plan.prepared_replacement,event=replace(event,payload=payload)))

def commit_entry(host,card,event):
    if FIELD not in event.payload:return
    setting=BorgEntrySetting.from_dict(event.payload[FIELD])
    if card.zone!='battlefield':raise ValueError('Assimilation entry must reach the battlefield')
    operations=(ContinuousOperation('add_types',('Artifact','Creature'),field='card_types'),
                ContinuousOperation('set_creature_subtypes',('borg',)))
    effect=ContinuousEffect(effect_id=f'assimilation:{setting.source_ref}:{card.logical_object_id}',source_id=setting.source_ref,
        layer=Layer.TYPE,sublayer='4',timestamp=host._next_zone_timestamp(),operations=operations,
        origin=ContinuousEffectOrigin.RESOLUTION,duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=('battlefield',)),locked_objects=(ContinuousObjectIdentity(card.object_id,card.logical_object_id),))
    commit_continuous_effect(host.state,effect)
