"""One ability-pair may return its exiled creature or exile an optional target."""
from collections.abc import Mapping
from hashlib import sha256
from _quorune_rules_native import native_borg_assimilation_text
from ..replacement.immutable import FrozenMap
from ..rules.event_subscriptions import FixedEventSubscription,fixed_event_subscription_condition
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX,validate_linked_ability_binding
CAPABILITY='zone.linked_assimilation.creature_entry'
OPERATION='linked_borg_assimilation'
TEMPLATE='linked-borg-assimilation-v1'
DEPENDENCIES=(CAPABILITY,'zone.exile.linked_ability_pair','trigger.subscription.fixed_multi_event',
    'trigger.event.normalized_zone_change','trigger.event.normalized_public_action','trigger.placement.apnap',
    'target.revalidate_resolution','counter.placement.quantity_replacement')

def pair(oracle_id,face_id,line):
    raw=f'{oracle_id}:{face_id}:{line}'.encode('utf8')
    return LINKED_ABILITY_BINDING_PREFIX+sha256(raw).hexdigest()[:24]
def condition():
    cond={'field':'card','op':'eq','value':'$source.ref'}
    return fixed_event_subscription_condition((FixedEventSubscription('permanent.enter',cond),FixedEventSubscription('creature.attacks',cond)))
def target_schema():return {'zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],'up_to':1}
def effect(binding):
    validate_linked_ability_binding(binding)
    return {'op':OPERATION,'schema_version':1,'binding_id':binding,'cards':'$targets','player':'$controller'}

def runtime_dependencies(program):
    if not any(row.get('op')==OPERATION for row in program.effects):return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    if (len(program.effects)!=1 or program.event!='permanent.enter' or program.active_zone!='battlefield'
        or FrozenMap(program.event_condition or {})!=FrozenMap(condition()) or FrozenMap(program.target_schema or {})!=FrozenMap(target_schema())
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.provenance.get('template_id')!=TEMPLATE):
        raise ValueError('Assimilation requires its one original entry-or-attack triggered ability')
    if FrozenMap(program.effects[0])!=FrozenMap(effect(program.effects[0].get('binding_id'))):raise ValueError('Assimilation pair changed')
    return DEPENDENCIES

def bind(host,item,raw):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..linked_ability_exile_state import current_linked_ability_exile
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind!='triggered_ability' or item.context.get('currently_resolving') is not True or program is None
        or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
        or FrozenMap(raw)!=FrozenMap(program.effects[0]) or item.context.get('targets_revalidated') is not True):
        raise ValueError('Assimilation lost its original resolving ability')
    source=ContinuousObjectIdentity(item.source_object_id,item.context.get('source_logical_object_id'))
    linked=current_linked_ability_exile(host,source=source,ability_pair=raw['binding_id'])
    eligible=[]
    for identity in linked:
        card=host.state.cards[identity.object_id]
        types,_,_=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
        if 'creature' in types:eligible.append(identity.to_dict())
    return {**raw,'player':item.controller,'cards':[ref for ref in item.targets if ref is not None],
            '_source':source.to_dict(),'_eligible':eligible,'_parent':item.ref}


def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)

def commit_assimilation_return(host, card, intent, replacement_selections):
    from ..errors import GameRuleError
    from ..linked_ability_exile_state import current_linked_ability_exile
    from ..semantic_runtime.zone_replacements import prepare_zone_change_replacement
    from ..rules.borg_entry_setting import BorgEntrySetting
    from ..zone_transition_model import prepare_move_entry_characteristics
    from ..zone_transitions import ZoneTransitionOwner

    linked = current_linked_ability_exile(host, source=intent.linked_source, ability_pair=intent.linked_pair)
    if not any(identity.object_id == card.object_id and identity.logical_object_id == card.logical_object_id
               for identity in linked):
        return ""
    setting = BorgEntrySetting(intent.entry_source_ref)
    characteristics, _ = prepare_move_entry_characteristics(
        host, card, None, False, "battlefield", cloaked=False, meld_entry=None, type_setting=setting,
    )
    prepared = prepare_zone_change_replacement(
        host, card, "battlefield", destination_controller=intent.new_controller,
        entry_characteristics=characteristics, effect_entry_counters=intent.effect_entry_counters,
        transition_kind=intent.transition_kind, selections=replacement_selections, error_type=GameRuleError,
    )
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id, "battlefield", controller=intent.new_controller,
        reason=intent.reason, semantic_events=True, putting_player=intent.actor,
        transition_kind=intent.transition_kind, prepared_replacement=prepared, resolution_entry_enchantment=setting,
    )
    return moved.ref if moved.zone == "battlefield" else ""
