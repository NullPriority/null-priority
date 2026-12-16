"""One declared Sphinx batch mills each player and seals its actual receipts."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import ATTACK_BATCH_CONDITION, QualifiedAttackBatchSpec, attack_batch_conditions
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import CommittedQuantityFollowup

CAPABILITY='zone.mill.sphinx_attack_each_player_free_cast'
FIELD='sphinx_attack_mill_cast_v1'
COUNT='sphinx_declared_attack_count'
RECEIPTS='sphinx_committed_mill_receipts'
OFFER='sphinx_milled_card_cast_offer'
ANY_RECEIPT='@remaining-mill-receipts'
REMAINING='sphinx_remaining_mill_owners'
MECHANIC='sphinx-attack-committed-mill-free-cast'
DEPENDENCIES=(CAPABILITY,'trigger.event.qualified_attack_batch','trigger.placement.apnap','zone.mill.fixed',
              'zone.mill.committed_public_cards','zone.change.destination_replacement')


def effect():return {'op':'mill','scope':'all_active_players','count':{'kind':COUNT,'schema_version':1},'followup':{FIELD:1}}


def batch_condition():
    query=ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),subtypes_any=('sphinx',))
    batch=QualifiedAttackBatchSpec(query).to_dict()
    return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
                   {'field':ATTACK_BATCH_CONDITION,'op':'gte','value':1,'attack_batch':batch}]}


def runtime_dependencies(program):
    marked=CAPABILITY in getattr(program,'capability_dependencies',()) or any(isinstance(e.get('followup'),Mapping) and FIELD in e['followup'] for e in program.effects)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('creature.attacks','battlefield')
            or FrozenMap(program.event_condition or {})!=FrozenMap(batch_condition())
            or len(program.effects)!=1 or FrozenMap(program.effects[0])!=FrozenMap(effect())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or not program.ability_id.startswith('trigger:')
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE,'one_or_more_event_batch',MECHANIC}<=set(program.coverage)):
        raise ValueError('Sphinx Mill cast requires its exact controlled declaration and each-player result')
    return DEPENDENCIES


def capture_count(host,source,program,event,context):
    if not runtime_dependencies(program):return {}
    from .attack_batches import qualified_attack_match_count
    if event!='creature.attacks':raise ValueError('Sphinx count requires the original declared attack')
    batch=program.event_condition['all'][1]
    count=qualified_attack_match_count(source,batch,context)
    if type(count) is not int or count<1:raise ValueError('Sphinx count lost its sealed attack declaration')
    return {COUNT:count}


def bind_count(host,item,raw):
    if not isinstance(raw.get('followup'),Mapping) or FIELD not in raw['followup']:return raw
    program=host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or item.kind not in {'triggered_ability', 'triggered_ability_copy'}
            or item.context.get('currently_resolving') is not True):
        raise ValueError('Sphinx Mill requires its original trusted resolving ability')
    count=item.context.get(COUNT)
    if type(count) is not int or count<1:raise ValueError('Sphinx Mill lost its declared attacker count')
    return {**raw,'count':count}


@dataclass(frozen=True,slots=True)
class SphinxMillFollowup:
    stack_ref:str
    count:int
    def __post_init__(self):
        if type(self.stack_ref) is not str or not self.stack_ref or type(self.count) is not int or self.count<1:
            raise ValueError('Sphinx Mill requires its resolving identity and declared count')
    def from_committed_results(self,host,results):
        from ..milling import MillResult,current_public_milled_cards
        item=next((row for row in host.state.stack if row.ref==self.stack_ref),None)
        if (item is None or item.context.get('currently_resolving') is not True
                or item.context.get(COUNT)!=self.count or RECEIPTS in item.context):
            raise GameRuleError('Sphinx Mill receipts lost their original resolving stack item')
        if tuple(row.player for row in results)!=tuple(host.apnap_order()) or any(
            not isinstance(row,MillResult) or row.requested_count!=self.count for row in results):
            raise GameRuleError('Sphinx Mill needs the complete per-player batch')
        saved=[];follow=[]
        for result in results:
            cards = current_public_milled_cards(host, result)
            identities = [
                {"object_id": card.object_id, "logical_object_id": card.logical_object_id, "ref": card.ref,
                 "destination": card.zone}
                for card in cards
            ]
            saved.append({'player':result.player,'cards':identities})
            if identities:follow.append(FrozenMap({'op':OFFER,'player':item.controller,'owner':result.player,'stack':item.ref}))
        item.context[RECEIPTS]=saved
        # Mill in APNAP order, but the resolving controller chooses spell order (608.2g).
        if len(follow) > 1:
            item.context[REMAINING] = [offer['owner'] for offer in follow]
            follow = [FrozenMap({**follow[0], 'owner': ANY_RECEIPT})]
        return CommittedQuantityFollowup(tuple(follow))


def _resolving_item(host,item,actor):
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {'triggered_ability', 'triggered_ability_copy'}
            or item.controller!=actor or item.targets
            or item.context.get('currently_resolving') is not True or actor not in host.active_seats
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(runtime_dependencies(program))<=set(program.capability_dependencies)):
        raise GameRuleError('Sphinx cast needs its original trusted resolving attack')
    return program


def receipt_cards(host,item,actor,owner):
    from ..zone_transition_model import PUBLIC_ZONES

    _resolving_item(host,item,actor)
    receipts=item.context.get(RECEIPTS)
    if not isinstance(receipts,(tuple,list)):raise GameRuleError('Sphinx cast lost the committed Mill batch')
    rows=[row for row in receipts if isinstance(row,Mapping) and row.get('player')==owner]
    if len(rows)!=1 or set(rows[0])!={'player','cards'} or not isinstance(rows[0]['cards'],(tuple,list)):
        raise GameRuleError('Sphinx cast needs one exact player receipt')
    found=[];seen=set()
    for row in rows[0]['cards']:
        if (not isinstance(row,Mapping) or set(row)!={'object_id','logical_object_id','ref','destination'}
                or any(type(v) is not str or not v for v in row.values())
                or row['destination'] not in PUBLIC_ZONES or row['object_id'] in seen):
            raise GameRuleError('Sphinx cast receipt identity is malformed')
        seen.add(row['object_id']);card=host.state.cards.get(row['object_id'])
        if (card is not None and card.ref==row['ref'] and card.logical_object_id==row['logical_object_id']
                and card.owner==owner and card.zone==row['destination'] and card.is_card_object and not card.face_down):
            found.append(card)
    return tuple(found)


def _available_cards(host, item, actor, owner):
    # Outstanding single-owner continuations keep their original scope.
    if REMAINING not in item.context:
        yield from receipt_cards(host, item, actor, owner)
        return
    remaining = item.context[REMAINING]
    if (owner != ANY_RECEIPT or not isinstance(remaining, (tuple, list))
            or not all(type(value) is str and value for value in remaining)
            or len(set(remaining)) != len(remaining)):
        raise GameRuleError("Invalid remaining Mill receipt set")
    for player in remaining:
        yield from receipt_cards(host, item, actor, player)


def cast_pairs(host,*,item,actor,effect):
    from ..discover_model import discover_options_fingerprint
    from .casting.face_queries import offered_cast_methods
    from .casting.proposal import build_cast_offer
    if (set(effect)!={'op','player','owner','stack'} or effect['op']!=OFFER
            or effect['player']!=actor or item is None or effect['stack']!=item.ref):
        raise GameRuleError('Sphinx cast offer lost its original owner and stack')
    rows=[]
    for card in _available_cards(host,item,actor,effect['owner']):
        for method,face in offered_cast_methods(host,card):
            if method is not None:continue
            proposal=build_cast_offer(host,actor,card,face_name=face,resolving_payment='free',resolving_origin=card.zone)
            if proposal.offer is None:continue
            offer=proposal.offer.to_dict(include_fingerprint=False)
            for price in offer['cost_options']:
                canonical={**price,'card':card.ref,'face':offer.get('face'),'from':card.zone}
                fingerprint=discover_options_fingerprint(({'incarnation':card.logical_object_id,'option':canonical},))
                rows.append(({**canonical,'id':'sphinx-mill:'+fingerprint},canonical,card))
    return tuple(rows)


def cast_options(host,*,item,actor,effect):
    clean={key:value for key,value in effect.items() if key!='_options_fingerprint'}
    return tuple(public for public,_,_ in cast_pairs(host,item=item,actor=actor,effect=clean))


@dataclass(frozen=True,slots=True)
class SphinxMillCastIntent:
    stack_ref:str
    actor:str
    owner:str
    options_fingerprint:str
    response:FrozenMap
    replacement_selections:tuple=()
    def __post_init__(self):
        from ..replacement.immutable import freeze_value
        if any(type(v) is not str or not v for v in (self.stack_ref,self.actor,self.owner,self.options_fingerprint)):
            raise ValueError('Sphinx cast intent needs its original stack, actor, owner and options')
        if not isinstance(self.response,Mapping) or any(str(k).startswith('_') for k in self.response):
            raise ValueError('Sphinx cast response contains internal fields')
        object.__setattr__(self,'response',FrozenMap(self.response))
        selections=freeze_value(self.replacement_selections,field='Sphinx cast replacements')
        if not isinstance(selections,tuple) or any(not isinstance(s,FrozenMap) and (type(s) is not str or not s) for s in selections):
            raise ValueError('Sphinx cast replacement selections are malformed')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):
        return {'stack_ref':self.stack_ref,'actor':self.actor,'owner':self.owner,
                'options_fingerprint':self.options_fingerprint,'response':thaw_value(self.response)}


def execute_cast(host,intent):
    from ..discover_model import discover_options_fingerprint
    from .resolving_cast_payments import commit_resolving_cast
    item=next((row for row in host.state.stack if row.ref==intent.stack_ref),None)
    offer={'op':OFFER,'player':intent.actor,'owner':intent.owner,'stack':intent.stack_ref}
    pairs=cast_pairs(host,item=item,actor=intent.actor,effect=offer)
    if discover_options_fingerprint(public for public,_,_ in pairs)!=intent.options_fingerprint:
        raise GameRuleError('Sphinx cast options changed')
    submitted=thaw_value(intent.response)
    matches=[(option,card) for public,option,card in pairs
             if submitted.get('cost_option') in (None,public['id']) and submitted.get('card',card.ref)==card.ref
             and submitted.get('face') in (None,option['face']) and submitted.get('from') in (None,option['from'])]
    if (len(matches)!=1 or submitted.get('cast_method') is not None
            or 'x' in submitted and (type(submitted['x']) is not int or submitted['x']!=0)):
        raise GameRuleError('Choose one captured card with X equal to zero')
    option,card=matches[0];identity=card.logical_object_id;object_id=card.object_id
    submitted.update(card=card.ref,cost_option=option['id'],auto_pay=True,**{'from':option['from']})
    if option['face'] is not None:submitted['face']=option['face']
    commit_resolving_cast(host,actor=intent.actor,response=submitted,origin=option['from'],
        payment_id=f'{item.ref}:sphinx-mill:{identity}',replacement_selections=intent.replacement_selections)
    card=host.state.cards[object_id]
    if card.zone!='stack' or card.logical_object_id==identity or card.controller!=intent.actor:
        raise GameRuleError('The selected milled card did not become its expected spell')
    if REMAINING in item.context:
        item.context[REMAINING] = [owner for owner in item.context[REMAINING] if owner != card.owner]


def node_capabilities(effects,target_schema,mechanics):
    if (target_schema is not None or len(effects)!=1 or FrozenMap(effects[0])!=FrozenMap(effect())
            or MECHANIC not in mechanics):return ()
    return DEPENDENCIES


def validate_intent_identity(value):
    if not isinstance(value,Mapping) or set(value)!={'stack_ref','actor','owner','options_fingerprint','response'}:
        raise ValueError('Sphinx cast replacement identity has a closed field set')
    return SphinxMillCastIntent(**value).identity()
