"""Closed source-tap, two-life, variable-token-tap colored mana payment."""
from collections.abc import Mapping
from dataclasses import dataclass,replace
from ..native_rules import native
native_hazel_mana_line = native.native_hazel_mana_line
native_hazel_payment = native.native_hazel_payment
native_hazel_token_candidates = native.native_hazel_token_candidates
from ..fixed_mana_abilities import FixedActivatedManaAbilitySpec,FixedManaMode
from ..replacement.immutable import FrozenMap
from ..errors import GameRuleError
KIND='source_tap_life_token_tap_mana'
HANDLER='ability.activated.mana.token-tap-life.v1'
CAPABILITY='mana.production.token_tap_life_combination'
OUTPUT={'kind':KIND,'schema_version':1}

def is_ability(ability):return isinstance(ability.dynamic_mana_output,Mapping) and ability.dynamic_mana_output.get('kind')==KIND

def validate_ability(ability):
    if (FrozenMap(ability.dynamic_mana_output)!=FrozenMap(OUTPUT) or not native_hazel_mana_line(' '.join(ability.oracle_line.split()))
        or not ability.mana_ability or not ability.tap_source or ability.life_payment!=2 or ability.zones!=('battlefield',)
        or ability.fixed_mana_outputs or ability.color_set_mana_output is not None or any(ability.mana.values())
        or ability.choices or ability.uncompiled_costs or ability.complex_symbols or ability.target_schema is not None
        or ability.loyalty_delta is not None or ability.activation_limit is not None or ability.mana_spend_restriction is not None
        or any((ability.untap_source,ability.sacrifice_source,ability.exile_source,ability.discard_source,
            ability.energy_payment,ability.random_discard_payment,ability.mana_cost_options,ability.activation_conditions,
            ability.fixed_mana_result,ability.source_counter_removal_cost,ability.generic_reduction_per_legendary_creature,
            ability.waterbend,ability.power_up,ability.announced_x_symbols,ability.forecast,ability.reconfigure,ability.boast,
            ability.mill_library_cost,ability.granting_attachment_payment,ability.source_counter_placement_cost,
            ability.crew_threshold is not None,ability.saddle_threshold is not None,ability.sorcery_speed))):
        raise ValueError('Token tap mana requires the complete original source, two life and variable tap cost')

@dataclass(frozen=True,slots=True)
class TokenTapManaSpec:
    costs: FixedActivatedManaAbilitySpec
    def __post_init__(self):
        if not isinstance(self.costs,FixedActivatedManaAbilitySpec) or self.costs.modes!=(FixedManaMode(green=1),):raise ValueError('Token tap mana costs require one fixed carrier')
        self.to_activated_ability()
    def to_dict(self):return {'costs':self.costs.to_dict(),'output':OUTPUT}
    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'costs','output'} or FrozenMap(value['output'])!=FrozenMap(OUTPUT):raise ValueError('Token tap mana descriptor is closed')
        return cls(FixedActivatedManaAbilitySpec.from_dict(value['costs']))
    def to_activated_ability(self):return replace(self.costs.to_activated_ability(),fixed_mana_outputs=(),dynamic_mana_output=FrozenMap(OUTPUT))

def candidates(host,actor,source):
    cards=tuple(host.state.cards.values())
    rows=[(card.ref,card.zone=='battlefield',card.phased_out,card.controller==actor and card.object_id!=source.object_id,
           card.is_token,card.tapped) for card in cards]
    return tuple(cards[index] for index in native_hazel_token_candidates(rows))

def offer(host,actor,source):
    rows=candidates(host,actor,source)
    return {'tap_token_cards':{'type':'object_ref_array','legal_refs':[c.ref for c in rows],
                'minimum':0,'maximum':len(rows),'distinct':True,'zone':'battlefield','label':'Tap tokens for mana'},
            'mana_output':{'type':'mana_bundle','colors':['W','U','B','R','G'],'total_from':'tap_token_cards',
                           'minimum':0,'maximum':len(rows),'label':'Choose the mana to add'}}

def plan(host,actor,source,response):
    refs=response.get('tap_token_cards',[]);output=response.get('mana_output',{})
    if type(refs) is not list or any(type(r) is not str for r in refs) or not isinstance(output,Mapping):raise GameRuleError('Choose distinct untapped tokens and their colored mana')
    if any(type(k) is not str or type(v) is not int for k,v in output.items()):raise GameRuleError('Mana output must be nonnegative integer colors')
    rows=candidates(host,actor,source);selected=native_hazel_payment(refs,list(output.items()),[(c.ref,c.logical_object_id) for c in rows])
    if selected is None:raise GameRuleError('Token selections or total mana are invalid')
    return {'schema_version':1,'source':source.logical_object_id,'tokens':[list(v) for v in selected],'output':dict(output)}

def pay(host,actor,source,raw,response):
    if not isinstance(raw,Mapping) or FrozenMap(raw)!=FrozenMap(plan(host,actor,source,response)):
        raise GameRuleError('The selected token incarnations or mana changed before payment')
    byref={c.ref:c for c in candidates(host,actor,source)}
    cards=[byref[ref] for ref,_ in raw['tokens']]
    from .waterbend_payments import tap_waterbend_objects
    tap_waterbend_objects(host,actor,cards,reason='Mana ability token tap cost')
    return [c.object_id for c in cards]

def output(ability,response):
    if not is_ability(ability):return None
    from ..util import normalize_mana_bundle
    raw=response.get('mana_output',{})
    if not isinstance(raw,Mapping):raise GameRuleError('Mana output is required')
    return normalize_mana_bundle(raw)
