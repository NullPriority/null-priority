"""Original monocolored search receipts and resolving exile casts."""
from collections.abc import Mapping
from dataclasses import dataclass
from _quorune_rules_native import native_ultimatum_search_body,native_distinct_monocolored_candidates
from ..discover_model import discover_options_fingerprint,discover_zone_counter
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap,freeze_value,thaw_value
from .library_selection import LibrarySelectionObjectIdentity

CAPABILITY='library.search.distinct_monocolor_opponent_exclusion_free_cast'
MECHANIC='distinct-monocolor-opponent-choice-free-casts'
OPERATION='distinct_monocolor_search_cast'
TEMPLATE='distinct-monocolor-opponent-exclusion-free-cast-v1'
DEPENDENCIES=(CAPABILITY,'library.search.fixed_counted','library.search.restriction.static',
    'library.shuffle.fixed_controller','zone.change.destination_replacement','zone.exile.resolving_spell')


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}


def template(text):
    if not native_ultimatum_search_body(' '.join(text.split())):return None
    from .spell_self_exile import SELF_EXILE

    return f"{TEMPLATE}+{SELF_EXILE.template}", (effect(),), None, (MECHANIC, SELF_EXILE.mechanic)


def node_capabilities(effects,target_schema,mechanics):
    if (target_schema is not None or len(effects)!=1 or FrozenMap(effects[0])!=FrozenMap(effect())
            or MECHANIC not in mechanics or 'spell-resolution-self-exile' not in mechanics):return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    marked=CAPABILITY in getattr(program,'capability_dependencies',()) or any(e.get('op')==OPERATION for e in program.effects)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('resolve','stack') or not program.ability_id.startswith('spell:')
            or len(program.effects)!=1 or FrozenMap(program.effects[0])!=FrozenMap(effect())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.event_condition is not None or program.trigger_limit is not None
            or program.destination!='exile' or MECHANIC not in program.coverage):
        raise ValueError('Ultimatum requires its complete original search, choice, free casts and terminal exile')
    return DEPENDENCIES


def require_item(host,actor,stack_ref):
    item=next((row for row in host.state.stack if row.ref==stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {'spell','spell_copy'} or item.controller!=actor
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('Ultimatum needs its original trusted resolving spell')
    return item


def selected_from_effect(effect):
    value=effect.get('selected')
    if not isinstance(value,(tuple,list)) or len(value)>3:raise ValueError('Ultimatum selected identities are malformed')
    rows=tuple(LibrarySelectionObjectIdentity.from_dict(row) for row in value)
    if len({row.object_id for row in rows})!=len(rows):raise ValueError('Ultimatum selected identities must be distinct')
    return rows


def current_exiled(host,actor,identities):
    result=[]
    for identity in identities:
        card=host.state.cards.get(identity.object_id)
        if (card is not None and card.owner==actor and card.ref==identity.ref and card.zone=='exile'
                and card.is_card_object and not card.face_down
                and card.zone_change_counter==discover_zone_counter(identity)+1):result.append(card)
    return tuple(result)


@dataclass(frozen=True,slots=True)
class UltimatumSearchExileIntent:
    actor:str
    stack_ref:str
    identities:tuple
    replacement_selections:tuple=()
    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.stack_ref)) or not isinstance(self.identities,(list,tuple)):
            raise ValueError('Ultimatum search movement needs the original controller and stack')
        identities=tuple(LibrarySelectionObjectIdentity.from_dict(v) for v in self.identities)
        if len(identities)>3 or len({i.object_id for i in identities})!=len(identities):raise ValueError('Ultimatum search selection is malformed')
        object.__setattr__(self,'identities',tuple(FrozenMap(i.to_dict()) for i in identities))
        selections=freeze_value(self.replacement_selections,field='Ultimatum search replacements')
        if not isinstance(selections,tuple):raise ValueError('Ultimatum replacements must be a sequence')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'identities':thaw_value(self.identities)}


def decode_search(value):
    if not isinstance(value,Mapping) or set(value)!={'actor','stack_ref','identities'}:raise ValueError('Search intent identity has closed fields')
    return UltimatumSearchExileIntent(**value).identity()


def execute_search(host,intent):
    from ..carddb_characteristics import library_card_rules_names
    from ..util import normalize_card_name
    from .library_search_rules import library_search_constraint,library_search_object_ids
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
    require_item(host,intent.actor,intent.stack_ref)
    if library_search_constraint(host,intent.actor).prohibited:raise GameRuleError('This library search is prohibited')
    allowed=set(library_search_object_ids(host,intent.actor,'library'));cards=[];facts=[]
    for raw in intent.identities:
        identity=LibrarySelectionObjectIdentity.from_dict(raw);card=host.state.cards.get(identity.object_id)
        if (card is None or card.object_id not in allowed or card.zone!='library' or card.owner!=intent.actor
                or card.ref!=identity.ref or card.logical_object_id!=identity.logical_object_id or not card.is_card_object):
            raise GameRuleError('A searched card changed its original library identity')
        data=host._effective_card_data(card);record=host.card_record(card)
        if record is None:raise GameRuleError('Searched library card metadata is unavailable')
        facts.append((list(data.get('colors') or ()),[normalize_card_name(name) for name in library_card_rules_names(record)]));cards.append(card)
    if not native_distinct_monocolored_candidates(facts):raise GameRuleError('Search needs distinct monocolored card names')
    if not cards:return ()
    return host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(intent.actor,
        tuple(c.ref for c in cards),('library',),'exile','Emergent Ultimatum search',owned_only=True,
        replacement_selections=intent.replacement_selections))


def cast_pairs(host,*,actor,stack_ref,effect):
    from .casting.face_queries import offered_cast_methods
    from .casting.proposal import build_cast_offer
    require_item(host,actor,stack_ref)
    identities=selected_from_effect(effect);cards=current_exiled(host,actor,identities);rows=[]
    for card in cards:
        for method,face in offered_cast_methods(host,card):
            if method is not None:continue
            proposal=build_cast_offer(host,actor,card,face_name=face,resolving_payment='free',resolving_origin='exile')
            if proposal.offer is None:continue
            offer=proposal.offer.to_dict(include_fingerprint=False)
            for price in offer['cost_options']:
                canonical={**price,'card':card.ref,'face':offer.get('face'),'from':'exile'}
                key=discover_options_fingerprint(({'identity':card.logical_object_id,'option':canonical},))
                rows.append(({**canonical,'id':'ultimatum-free:'+key},canonical,card))
    return tuple(rows)


def options(host,*,item,actor,effect):
    if effect.get('stage')!='cast':return ()
    return tuple(public for public,_,_ in cast_pairs(host,actor=actor,stack_ref=item.ref,effect=effect))


@dataclass(frozen=True,slots=True)
class UltimatumCastIntent:
    actor:str
    stack_ref:str
    effect:FrozenMap
    options_fingerprint:str
    response:FrozenMap
    replacement_selections:tuple=()
    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.stack_ref,self.options_fingerprint)):
            raise ValueError('Ultimatum casting needs actor, stack and issued options')
        if not isinstance(self.effect,Mapping) or not isinstance(self.response,Mapping) or any(str(k).startswith('_') for k in self.response):
            raise ValueError('Ultimatum cast effect or response is malformed')
        object.__setattr__(self,'effect',FrozenMap(self.effect));object.__setattr__(self,'response',FrozenMap(self.response))
        selected_from_effect(self.effect)
        selections=freeze_value(self.replacement_selections,field='Ultimatum cast replacements')
        if not isinstance(selections,tuple):raise ValueError('Ultimatum replacements must be a sequence')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'effect':thaw_value(self.effect),
        'options_fingerprint':self.options_fingerprint,'response':thaw_value(self.response)}


def decode_cast(value):
    if not isinstance(value,Mapping) or set(value)!={'actor','stack_ref','effect','options_fingerprint','response'}:
        raise ValueError('Ultimatum cast intent has closed fields')
    return UltimatumCastIntent(**value).identity()


def execute_cast(host,intent):
    from .resolving_cast_payments import commit_resolving_cast
    pairs=cast_pairs(host,actor=intent.actor,stack_ref=intent.stack_ref,effect=intent.effect)
    if discover_options_fingerprint(public for public,_,_ in pairs)!=intent.options_fingerprint:
        raise GameRuleError('Ultimatum cast choices changed')
    response=thaw_value(intent.response)
    matches=[(option,card) for public,option,card in pairs if response.get('cost_option') in (None,public['id'])
             and response.get('card',card.ref)==card.ref and response.get('face') in (None,option['face'])]
    if (len(matches)!=1 or response.get('cast_method') is not None or response.get('from') not in (None,'exile')
            or 'x' in response and (type(response['x']) is not int or response['x']!=0)):
        raise GameRuleError('Choose one original exiled card with X equal to zero')
    option,card=matches[0];original=card.logical_object_id;object_id=card.object_id
    response.update(card=card.ref,cost_option=option['id'],auto_pay=True,**{'from':'exile'})
    if option['face'] is not None:response['face']=option['face']
    commit_resolving_cast(host,actor=intent.actor,response=response,origin='exile',
        payment_id=f'{intent.stack_ref}:ultimatum:{original}',replacement_selections=intent.replacement_selections)
    card=host.state.cards[object_id]
    if card.zone!='stack' or card.logical_object_id==original or card.controller!=intent.actor:
        raise GameRuleError('The chosen exiled card did not become its expected spell')


def is_closed_program(program):
    try:required=runtime_dependencies(program)
    except (KeyError,TypeError,ValueError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
