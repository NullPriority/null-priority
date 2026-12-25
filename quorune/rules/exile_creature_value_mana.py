"""Selected creature exile and restricted mana based on the moved object's value."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..native_rules import native
native_exile_creature_mana_amount = native.native_exile_creature_mana_amount
native_exile_creature_mana_line = native.native_exile_creature_mana_line
native_exile_creature_mana_plan = native.native_exile_creature_mana_plan
native_fixed_activation_profile = native.native_fixed_activation_profile
native_turn_result_fields = native.native_turn_result_fields
from ..activation_cost_choice import CostChoice
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..sacrifice_union_model import controlled_permanent_predicate

CAPABILITY='mana.production.exile_controlled_creature_value_plus_one'
HANDLER='ability.activated.mana.exile-creature-value.v1'
KIND='exile_creature_value_plus_one_mana'
OUTPUT=FrozenMap({'kind':KIND,'schema_version':1})
RESTRICTION='creature_spell_only'


def cost_choice():
    return CostChoice(kind='exile_one_from_battlefield',zone='battlefield',
        predicate=FrozenMap(controlled_permanent_predicate(types_all=('creature',)).to_dict()))


def is_ability(ability):
    return isinstance(ability.dynamic_mana_output,Mapping) and ability.dynamic_mana_output.get('kind')==KIND


def validate_ability(ability):
    if (not native_turn_result_fields(ability.dynamic_mana_output, None, OUTPUT, None)
            or not native_exile_creature_mana_line(' '.join(ability.oracle_line.split()))
            or ability.mana_spend_restriction != RESTRICTION
            or not native_fixed_activation_profile(
                ability, (cost_choice(),), (), ("mana_ability",),
                ("fixed_mana_outputs", "uncompiled_costs", "complex_symbols", "tap_source", "untap_source",
                 "sacrifice_source", "exile_source", "discard_source", "life_payment", "energy_payment",
                 "activation_limit", "random_discard_payment", "mana_cost_options", "activation_conditions",
                 "fixed_mana_result", "source_counter_removal_cost", "waterbend", "power_up", "announced_x_symbols",
                 "forecast", "reconfigure", "boast", "mill_library_cost", "granting_attachment_payment",
                 "source_counter_placement_cost", "sorcery_speed"),
                ("color_set_mana_output", "target_schema", "loyalty_delta", "crew_threshold", "saddle_threshold"),
            )):
        raise ValueError('Creature-exile mana requires the exact selected cost and restricted output')



@dataclass(frozen=True,slots=True)
class ExileCreatureValueManaSpec:
    ability: object
    def __post_init__(self):
        from ..abilities import ActivatedAbility
        if not isinstance(self.ability,ActivatedAbility):raise ValueError('Expected a typed mana ability')
        validate_ability(self.ability)
    def to_dict(self):return self.ability.to_dict()
    @classmethod
    def from_dict(cls,value):
        from ..abilities import ActivatedAbility
        return cls(ActivatedAbility.from_dict(value))
    def to_activated_ability(self):return self.ability


def candidates(host,actor,source,ability):
    from .activation_costs import activation_choice_candidates
    legal=activation_choice_candidates(host,actor,source,cost_choice(),ability=ability)
    rows=[]
    from ..public_quantity_reductions import public_mana_value
    for ref in legal:
        card=host._resolve_object(actor,ref,zones={'battlefield'},controlled_only=True)
        data=host._effective_card_data(card);types,_,_=host._type_parts(str(data.get('type_line') or ''))
        value=public_mana_value(data)
        if type(value) not in (int,float) or value<0 or not float(value).is_integer():
            raise GameRuleError('A creature cost needs its current integral mana value')
        rows.append((card.ref,card.logical_object_id,card.controller==actor,'creature' in types,int(value)))
    return tuple(rows)



def offer(host,actor,source,ability):
    rows=candidates(host,actor,source,ability)
    return {'cost_cards':{'type':'object_ref_array','legal_refs':[row[0] for row in rows],
                'minimum':1,'maximum':1,'distinct':True,'zone':'battlefield','payment':'exile',
                'label':'Exile a creature you control'},
            'mana_color':{'type':'string','enum':['W','U','B','R','G'],'label':'Choose the mana color'}}

def plan(host,actor,source,ability,response):
    validate_ability(ability)
    if not isinstance(response,Mapping):raise GameRuleError('Choose a creature and one mana color')
    refs=response.get('cost_cards',response.get('cost_objects'))
    if not isinstance(refs,(tuple,list)) or len(refs)!=1 or type(refs[0]) is not str:
        raise GameRuleError('Exile exactly one controlled creature')
    color=response.get('mana_color')
    if type(color) is not str:raise GameRuleError('Choose exactly one mana color')
    result=native_exile_creature_mana_plan(refs[0],color,list(candidates(host,actor,source,ability)))
    if result is None:raise GameRuleError('Creature or color selection is stale or illegal')
    ref,identity,color,amount=result
    return FrozenMap({'schema_version':1,'actor':actor,'source':source.logical_object_id,
        'ref':ref,'identity':identity,'color':color,'amount':amount})


def pay(host,actor,source,ability,response,receipt):
    from .activation_costs import pay_fixed_zone_change_cost
    if FrozenMap(receipt)!=plan(host,actor,source,ability,response):
        raise GameRuleError('The creature mana proposal changed before its cost')
    cost=cost_choice().fixed_zone_change_cost()
    return pay_fixed_zone_change_cost(host,actor=actor,cost=cost,refs=[receipt['ref']],
        response=response,reason='mana ability cost')


def committed_information(host, receipt, paid_objects):
    if len(paid_objects) != 1:
        raise GameRuleError('The creature exile cost did not commit')
    moved = host.state.cards.get(paid_objects[0])
    if moved is None or moved.zone != 'exile' or moved.logical_object_id == receipt['identity']:
        # A replacement can change the payment event. Use the sealed last-known value.
        return receipt
    from ..public_quantity_reductions import public_mana_value

    amount = native_exile_creature_mana_amount(public_mana_value(host._effective_card_data(moved)))
    if amount is None:
        raise GameRuleError('The exiled object has no supported mana value')
    return {**receipt, 'amount': amount}


def output(receipt):
    if (not isinstance(receipt,Mapping) or set(receipt)!={'schema_version','actor','source','ref','identity','color','amount'}
            or type(receipt['schema_version']) is not int or receipt['schema_version']!=1
            or receipt['color'] not in ('W','U','B','R','G') or type(receipt['amount']) is not int or receipt['amount']<1):
        raise GameRuleError('Restricted creature mana requires its original committed quote')
    from ..util import normalize_mana_bundle
    return normalize_mana_bundle({receipt['color']:receipt['amount']})
