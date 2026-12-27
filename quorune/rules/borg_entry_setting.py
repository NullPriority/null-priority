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

def graveyard_entry_inputs(source, actor, cards):
    """Attach both CR 701.72b riders to the same simultaneous graveyard entry proposal."""
    from ..entry_results import EntryCharacteristicAddition
    from ..semantic_runtime.borg_return_intent import assimilation_counter

    addition = EntryCharacteristicAddition(source, (), (), prospective=True, assimilate=True)
    counters = (assimilation_counter(actor, source.stack_ref),)
    return {
        "entry_characteristic_additions": {card.object_id: addition for card in cards},
        "effect_entry_counters": {card.object_id: counters for card in cards},
    }


def borg_type_operations():
    return (
        ContinuousOperation('add_types', ('Artifact', 'Creature'), field='card_types'),
        ContinuousOperation('set_creature_subtypes', ('borg',)),
    )


def _borg_type_effect(card, *, effect_id, source_ref, timestamp):
    return ContinuousEffect(
        effect_id=effect_id,
        source_id=source_ref,
        layer=Layer.TYPE,
        sublayer='4',
        timestamp=timestamp,
        operations=borg_type_operations(),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=('battlefield',)),
        locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
    )


def commit_graveyard_entries(host, source, cards):
    """Use the reserved batch timestamp with one zone-object lock per surviving entrant."""
    from ..continuous_effect_state import _component_timestamp, commit_continuous_effect

    effects = tuple(
        _borg_type_effect(
            card,
            effect_id=f"assimilation:{source.stack_ref}:{card.logical_object_id}",
            source_ref=source.stack_ref,
            timestamp=entry_clock(host, card),
        )
        for card in cards
    )
    journal = host.state.continuous_effects
    ids = {effect.effect_id for effect in effects}
    if (not effects or len(ids) != len(effects) or journal is None
            or any(effect.effect_id in ids for effect in journal)):
        raise ValueError("Assimilation requires distinct battlefield entry identities")
    stamp = _component_timestamp(host, source, cards, ContinuousEffectDuration.ZONE_OBJECT)
    for effect in effects:
        commit_continuous_effect(host.state, replace(effect, timestamp=stamp))


def _commit_borg_type_effect(host, card, *, effect_id, source_ref):
    effect = _borg_type_effect(
        card, effect_id=effect_id, source_ref=source_ref, timestamp=entry_clock(host, card) + 1,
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
