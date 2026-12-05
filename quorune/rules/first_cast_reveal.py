"""First-spell top reveal and exact linked free-cast permission."""
from collections.abc import Mapping
from dataclasses import dataclass
from _quorune_rules_native import native_revealed_card_is_less
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap,freeze_value,thaw_value
from .spell_cast_events import SpellCastEvent

CAPABILITY='library.reveal.first_spell_less_mana_free_cast_or_hand'
OPERATION='first_spell_reveal_top'
SNAPSHOT='first_spell_reveal_cast_snapshot_v1'
TEMPLATE='first-spell-reveal-less-mana-cast-or-hand-v1'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_spell_cast','trigger.effect.fixed_event',
    'trigger.placement.apnap','zone.change.destination_replacement','zone.single_owner_move.fixed_destination')


def condition():return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
                              {'field':'caster_spell_number','op':'eq','value':1}]}


def effect():return {'op':OPERATION,'player':'$controller','schema_version':1}


def runtime_dependencies(program):
    if CAPABILITY not in getattr(program,'capability_dependencies',()) and not any(e.get('op')==OPERATION for e in program.effects):return ()
    if ((program.event,program.active_zone)!=('spell.cast','battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=(FrozenMap(effect()),)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('First-cast reveal requires its original first spell and complete linked result')
    return DEPENDENCIES


def capture(program,event,context,controller):
    if not runtime_dependencies(program):return {}
    cast=SpellCastEvent.from_context(context)
    if (event!='spell.cast' or cast.controller!=controller or cast.caster_spell_number!=1
            or cast.mana_value is None or not cast.mana_value.is_integer()):
        raise ValueError('The first-cast reveal lost its committed spell and mana value')
    return {SNAPSHOT:{'controller':controller,'stack':cast.stack_ref,'identity':cast.logical_object_id,
                      'mana_value':int(cast.mana_value)}}


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key)
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('First-cast reveal requires the original resolving trigger')
    snapshot=item.context.get(SNAPSHOT)
    copied_from = item.context.get("copied_from_stack")
    is_copy = type(copied_from) is str and bool(copied_from)
    if (not isinstance(snapshot, Mapping) or set(snapshot) != {"controller", "stack", "identity", "mana_value"}
            or (snapshot["controller"] != item.controller and not is_copy)
            or type(snapshot["mana_value"]) is not int or snapshot["mana_value"] < 0
            or any(type(snapshot[key]) is not str or not snapshot[key] for key in ("controller", "stack", "identity"))):
        raise ValueError('The first spell snapshot is malformed')
    return {**raw,'snapshot':thaw_value(snapshot)}


def _require_item(host,item,actor,effect):
    if (item is None or item.controller!=actor or item.context.get('currently_resolving') is not True
            or item.context.get(SNAPSHOT)!=effect['snapshot']):raise GameRuleError('The first spell receipt changed')
    program=host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('The first spell has no current trusted resolving ability')


def cast_pairs(host,*,item,actor,effect):
    from .casting.face_queries import offered_cast_methods
    from .casting.proposal import build_cast_offer
    from ..public_quantity_reductions import public_mana_value
    _require_item(host,item,actor,effect)
    identity=effect['revealed'];card=host.state.cards.get(identity['object_id'])
    library=host.state.players[actor].zones['library']
    if (card is None or card.zone!='library' or card.owner!=actor or card.logical_object_id!=identity['logical_object_id']
            or card.ref!=identity['ref'] or not library or library[-1]!=card.object_id or not card.is_card_object):return ()
    data=host._effective_card_data(card);types,_,_=host._type_parts(str(data.get('type_line') or ''))
    amount=public_mana_value(data)
    if not native_revealed_card_is_less(amount,effect['snapshot']['mana_value'],'land' not in types):return ()
    rows=[]
    for method,face in offered_cast_methods(host,card):
        if method is not None:continue
        offer=build_cast_offer(host,actor,card,face_name=face,resolving_payment='free',resolving_origin='library')
        if offer.offer is None:continue
        value=offer.offer.to_dict(include_fingerprint=False)
        for price in value['cost_options']:
            canonical={**price,'card':card.ref,'face':value.get('face'),'from':'library'}
            key=discover_options_fingerprint(({'identity':card.logical_object_id,'option':canonical},))
            rows.append(({**canonical,'id':'first-spell-reveal:'+key},canonical,card))
    return tuple(rows)


def options(host,*,item,actor,effect):
    clean={key:value for key,value in effect.items() if key!='_options_fingerprint'}
    return tuple(public for public,_,_ in cast_pairs(host,item=item,actor=actor,effect=clean))


@dataclass(frozen=True,slots=True)
class FirstRevealCastIntent:
    actor:str
    stack_ref:str
    effect:FrozenMap
    options_fingerprint:str
    response:FrozenMap
    replacement_selections:tuple=()
    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.stack_ref,self.options_fingerprint)):
            raise ValueError('First-cast resolution needs actor, stack and issued options')
        if not isinstance(self.effect,Mapping) or not isinstance(self.response,Mapping) or any(str(k).startswith('_') for k in self.response):
            raise ValueError('First-cast resolution requires closed effect and public response')
        object.__setattr__(self,'effect',FrozenMap(self.effect));object.__setattr__(self,'response',FrozenMap(self.response))
        selections=freeze_value(self.replacement_selections,field='first-cast replacements')
        if not isinstance(selections,tuple):raise ValueError('First-cast replacements must be a sequence')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'effect':thaw_value(self.effect),
                               'options_fingerprint':self.options_fingerprint,'response':thaw_value(self.response)}


def decode_intent(value):
    if not isinstance(value,Mapping) or set(value)!={'actor','stack_ref','effect','options_fingerprint','response'}:
        raise ValueError('First-cast replacement identity has closed fields')
    return FirstRevealCastIntent(**value).identity()


def execute_cast(host,intent):
    from .resolving_cast_payments import commit_resolving_cast
    item=next((row for row in host.state.stack if row.ref==intent.stack_ref),None)
    pairs=cast_pairs(host,item=item,actor=intent.actor,effect=intent.effect)
    if discover_options_fingerprint(public for public,_,_ in pairs)!=intent.options_fingerprint:
        raise GameRuleError('The revealed top card cast choices changed')
    response=thaw_value(intent.response)
    matches=[(price,card) for public,price,card in pairs if response.get('cost_option') in (None,public['id'])
             and response.get('card',card.ref)==card.ref and response.get('face') in (None,price['face'])]
    if (len(matches)!=1 or response.get('cast_method') is not None or response.get('from') not in (None,'library')
            or 'x' in response and (type(response['x']) is not int or response['x']!=0)):
        raise GameRuleError('Choose the original revealed card with X equal to zero')
    price,card=matches[0];identity=card.logical_object_id;object_id=card.object_id
    response.update(card=card.ref,cost_option=price['id'],auto_pay=True,**{'from':'library'})
    if price['face'] is not None:response['face']=price['face']
    commit_resolving_cast(host,actor=intent.actor,response=response,origin='library',
        payment_id=f'{item.ref}:first-reveal:{identity}',replacement_selections=intent.replacement_selections)
    card=host.state.cards[object_id]
    if card.zone!='stack' or card.logical_object_id==identity or card.controller!=intent.actor:
        raise GameRuleError('The revealed card did not become the authorized spell')


def node_capabilities(effects,target_schema,mechanics):
    if target_schema is not None or len(effects)!=1 or FrozenMap(effects[0])!=FrozenMap(effect()):return ()
    return DEPENDENCIES
