"""Declared-token attack history and exact exiled-card conditional play."""
from collections.abc import Mapping
from _quorune_rules_native import native_has_token_attack
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import ATTACK_BATCH_CONDITION,QualifiedAttackBatchSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap

CAPABILITY='zone.impulse_access.token_attack_turn_permission'
OPERATION='token_attack_top_exile'
GRANT='token_attack_exile_play_grant_v1'
PERMISSIONS='token_attack_exile_permissions_v1'
TEMPLATE='declared-token-player-attack-exile-play-v1'
DEPENDENCIES=(CAPABILITY,'trigger.event.qualified_attack_batch','trigger.effect.fixed_event',
    'trigger.placement.apnap','zone.change.destination_replacement','zone.impulse_access.fixed')


def condition():
    spec=QualifiedAttackBatchSpec(ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),token=True),
                                  minimum=1,grouping='player').to_dict()
    return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
                   {'field':ATTACK_BATCH_CONDITION,'op':'gte','value':1,'attack_batch':spec}]}


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}


def runtime_dependencies(program):
    if CAPABILITY not in getattr(program,'capability_dependencies',()) and not any(e.get('op')==OPERATION for e in program.effects):return ()
    if ((program.event,program.active_zone)!=('creature.attacks','battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=(FrozenMap(effect()),)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or not {CURRENT_ABILITY_FRAGMENT_COVERAGE,'one_or_more_event_batch'}<=set(program.coverage)):
        raise ValueError('Token attack play requires its exact player-grouped declaration and exile')
    return DEPENDENCIES


def node_capabilities(effects,target_schema,mechanics):
    if target_schema is not None or len(effects)!=1 or FrozenMap(effects[0])!=FrozenMap(effect()):return ()
    return DEPENDENCIES


def grant(host,effect,*,actor,reason):
    from ..errors import GameRuleError
    from ..discover_model import discover_zone_counter
    from ..rules.library_selection import LibrarySelectionObjectIdentity
    from ..impulse_access_model import ImpulseAccessDuration
    marker=effect.get(GRANT)
    if (not isinstance(marker,Mapping) or set(marker)!={'stack','identity'} or type(marker['stack']) is not str
            or effect.get('player')!=actor):raise GameRuleError('Token-attack grant has malformed source')
    before=LibrarySelectionObjectIdentity.from_dict(marker['identity'])
    item=next((row for row in host.state.stack if row.ref==marker['stack']),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.controller!=actor or item.context.get('currently_resolving') is not True
            or item.kind not in {'triggered_ability','triggered_ability_copy'} or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('Token-attack grant requires its original resolving source')
    card=host.state.cards.get(before.object_id)
    if (card is None or card.owner!=actor or card.ref!=before.ref or card.zone!='exile' or card.face_down
            or not card.is_card_object or card.zone_change_counter!=discover_zone_counter(before)+1):return None
    grants=dict(card.annotations.get(PERMISSIONS) or {})
    grants[actor]={'schema_version':1,'player':actor,'zone':'exile','allow_land':True,'allow_spell':True,
        'without_mana_cost':False,'duration':ImpulseAccessDuration.UNTIL_USED.value,
        'not_before_turn_sequence':host.state.turn_sequence,'linked_play_incarnation':card.logical_object_id,
        'logical_object_id':card.logical_object_id}
    card.annotations[PERMISSIONS]=grants
    host._log(actor,'permission.play',f'{actor} may play the exiled card on a turn they attacked with a token.',
              {'player':actor,'object':card.ref,'reason':reason},changed_objects=[card.object_id],changed_players=[actor])
    return card.ref


def current_permission(state,actor,card):
    from ..impulse_access import temporary_play_permission_is_current
    grants=card.annotations.get(PERMISSIONS)
    grant=grants.get(actor) if isinstance(grants,Mapping) else None
    fields={'schema_version','player','zone','allow_land','allow_spell','without_mana_cost','duration',
            'not_before_turn_sequence','linked_play_incarnation','logical_object_id'}
    if (not isinstance(grant,Mapping) or set(grant)!=fields or type(grant.get('schema_version')) is not int
            or grant['schema_version']!=1 or grant.get('logical_object_id')!=card.logical_object_id
            or grant.get('allow_land') is not True or grant.get('allow_spell') is not True
            or grant.get('without_mana_cost') is not False or card.owner!=actor or card.face_down
            or not card.is_card_object or getattr(state.config,'token_attack_history_version',None)!=1
            or not temporary_play_permission_is_current(state,actor,card,grant)):
        return None
    history=state.turn_history
    if history is None or history.turn_sequence!=state.turn_sequence:return None
    attacks=[event for event in history.events if event.kind=='creature_attacked']
    if any(type(event.token) is not bool for event in attacks):return None
    facts=[(event.actor==actor,event.token) for event in attacks]
    return grant if native_has_token_attack(facts) else None
