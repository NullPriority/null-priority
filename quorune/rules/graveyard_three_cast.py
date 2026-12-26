"""Source-own-turn graveyard creature permission with three other exile costs."""
from ..native_rules import native
native_graveyard_cast_three_others = native.native_graveyard_cast_three_others
native_distinct_cost_groups = native.native_distinct_cost_groups
native_available_unreserved_references = native.native_available_unreserved_references
native_exact_three_references = native.native_exact_three_references
native_collect_cost_references = native.native_collect_cost_references
from ..additional_cost_vocabulary import EXILE_ONE_FROM_GRAVEYARD_COST
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .casting_additional_costs import FixedZoneChangeAdditionalCost,fixed_zone_change_additional_cost,fixed_zone_change_cost_candidates

CAPABILITY='casting.permission.own_turn_creature_graveyard_three_other_exile'
HANDLER='permission.cast.own-turn-creature-three-other-exile.v1'
CHOICE='kotis_exile_cards'


def spec():
    from .turn_cast_grant_model import TurnCastGrantScope,TurnCastGrantSpec
    return TurnCastGrantSpec(('graveyard',),(ObjectQuerySpec(types_all=('creature',)),),
                             source_scope=TurnCastGrantScope.THREE_OTHER_EXILE_ON_OWN_TURN)


def descriptor():return {'handler_id':HANDLER,'schema_version':1,'event':'cast.cost',
    'requires_complete_card_program':True,'grant':spec().to_dict()}


def template(text):
    if not native_graveyard_cast_three_others(' '.join(text.split())):return None
    return 'own-turn-creature-graveyard-three-other-exile-v1',descriptor(),spec().capability_dependencies


def exile_cost():
    return FixedZoneChangeAdditionalCost(EXILE_ONE_FROM_GRAVEYARD_COST,'exile_cards',
        ObjectQuerySpec(zones=('graveyard',),owner='$actor',known_to_actor=True),count=3).to_descriptor()


def is_kotis_use(option):
    from .turn_cast_grant_model import TURN_CAST_GRANT_FIELD,validate_turn_cast_grant_use
    use=option.get(TURN_CAST_GRANT_FIELD)
    return use is not None and validate_turn_cast_grant_use(use).grants_three_other_exile


def decorate(option):
    result=dict(option);extra=result.get('_additional_option_costs',())
    result['_additional_option_costs']=[*extra,exile_cost()]
    return result


def _existing_selected_refs(costs,response):
    fields=set()
    for raw in costs:
        try:cost=fixed_zone_change_additional_cost(raw)
        except (TypeError,ValueError):continue
        if cost is not None:fields.add(cost.choice_field)
    groups=[]
    for field in fields|{'cost_cards'}:
        values=response.get(field,())
        if isinstance(values,(list,tuple)):groups.append([v for v in values if type(v) is str])
    return native_collect_cost_references(groups)


def _joint_zone_feasible(host,seat,source,costs):
    # Normal additional-cost owner already validates each distinct family;
    # this search proves that repeated zone groups admit distinct physical cards.
    groups=[]
    for raw in costs:
        try:cost=fixed_zone_change_additional_cost(raw)
        except (TypeError,ValueError):return False
        if cost is None:continue
        if cost.count_parameter is not None:return False
        candidates=tuple(fixed_zone_change_cost_candidates(host,actor=seat,cost=cost,exclude_object_id=source.object_id))
        if len(candidates)<cost.count:return False
        groups.append((cost.count,candidates))
    return native_distinct_cost_groups(groups)


def select_cost(host,seat,source,option,costs,response,*,position,hint,choice_schema,ordinary):
    if not is_kotis_use(option):return None
    if not costs or FrozenMap(costs[-1])!=FrozenMap(exile_cost()):return False,None
    if hint and not _joint_zone_feasible(host,seat,source,costs):return False,None
    if position<len(costs)-1:
        # The existing owner handles each original cost; the granted cost has a
        # separate public submission field and is not mistaken for that cost.
        base_option={key:value for key,value in option.items() if key!='source_cast_grant'}
        return ordinary(host,seat,source,base_option,costs[:-1],response,position=position,hint=hint,choice_schema=choice_schema)
    cost=fixed_zone_change_additional_cost(costs[-1]);excluded=_existing_selected_refs(costs[:-1],response)
    candidates=tuple(native_available_unreserved_references(list(fixed_zone_change_cost_candidates(
        host,actor=seat,cost=cost,exclude_object_id=source.object_id)),excluded))
    choice_schema[CHOICE]={'type':'object_ref_array','count':3,'legal_refs':list(candidates),
                           'zone':'graveyard','destination':'exile','payment':'exile'}
    if len(candidates)<3:return False,None
    if hint:return True,None
    refs=response.get(CHOICE)
    if not isinstance(refs,(list,tuple)) or any(type(ref) is not str for ref in refs):return False,None
    if not native_exact_three_references(list(refs),list(candidates)):return False,None
    return True,{'kind':'zone_change','operation':EXILE_ONE_FROM_GRAVEYARD_COST,'cards':list(refs),'cost_position':position}


def revalidate(host,seat,card,option,*,origin):
    from .turn_cast_grant_model import TURN_CAST_GRANT_FIELD
    from .casting.turn_cast_grants import current_turn_cast_grants,underlying_cast_cost_option_id
    if not is_kotis_use(option):return
    use=option[TURN_CAST_GRANT_FIELD];underlying_cast_cost_option_id(option)
    if (origin!='graveyard' or not option.get('additional_costs')
            or FrozenMap(option['additional_costs'][-1])!=FrozenMap(exile_cost())):
        raise ValueError('The granted graveyard cast lost its exact additional exile cost')
    if not any(use=={**current,'original_cost_id':use['original_cost_id']}
               for current in current_turn_cast_grants(host,seat,card,cast_type_line=option.get('cast_type_line'))):
        raise ValueError('The source, turn, or selected graveyard creature permission changed')
