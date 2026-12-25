from __future__ import annotations

"""Domain models and compilers for version-locked cumulative upkeep costs (v9-v11)."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from .native_rules import native as _native_codecs

# --- cumulative_alt_upkeep ---

CUMULATIVE_ALTERNATIVE_MANA_CAPABILITY='counter.producer.cumulative_upkeep_alternative_mana'
_COLORS=frozenset('WUBRG')
_KEYS=('GENERIC','W','U','B','R','G','C')

@dataclass(frozen=True,slots=True)
class CumulativeAlternativeManaSpec:
    colors: tuple[str,str]
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version)is not int or self.schema_version!=1:
            raise ValueError('Alternative upkeep price requires descriptor one')
        if not isinstance(self.colors,tuple) or len(self.colors)!=2 or any(type(c)is not str or c not in _COLORS for c in self.colors) or self.colors[0]==self.colors[1]:
            raise ValueError('Alternative upkeep requires two distinct printed colors')

    def to_dict(self):
        return {'schema_version':self.schema_version,'colors':list(self.colors)}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'schema_version','colors'} or not isinstance(value['colors'],(tuple,list)):
            raise ValueError('Alternative upkeep descriptor fields are malformed')
        return cls(tuple(value['colors']),value['schema_version'])

    def effect(self):
        return {'op':'offer_optional_mana_payment','schema_version':9,'player':'$controller','source':'$source.zone_object','alternative_mana_price':self.to_dict()}

    @classmethod
    def from_effect(cls,value,*,actor='$controller',source='$source.zone_object'):
        if not isinstance(value,Mapping) or set(value)!={'op','schema_version','player','source','alternative_mana_price'} or value['op']!='offer_optional_mana_payment' or type(value['schema_version'])is not int or value['schema_version']!=9 or value['player']!=actor or value['source']!=source:
            raise ValueError('Alternative upkeep requires the bound version-nine wrapper')
        return cls.from_dict(value['alternative_mana_price'])

    def declared_count(self,age,counts):
        if type(age)is not int or age<0 or not isinstance(counts,Mapping) or set(counts)-set(self.colors) or any(type(n)is not int or n<0 for n in counts.values()):
            raise ValueError('Alternative upkeep proposal counts are malformed')
        total=sum(counts.values())
        if total>age:raise ValueError('Too many proposed age costs')
        return total

    def propose(self,age,counts,color):
        total=self.declared_count(age,counts)
        if type(color)is not str or color not in self.colors or total>=age:
            raise ValueError('Choose one printed color for an unfilled age cost')
        return {c:counts.get(c,0)+int(c==color) for c in self.colors}

    def requirements(self,age,counts):
        if self.declared_count(age,counts)!=age:raise ValueError('Pay the entire declared upkeep vector or none')
        return {key:counts.get(key,0) for key in _KEYS}

    @property
    def capabilities(self):
        return (CUMULATIVE_ALTERNATIVE_MANA_CAPABILITY,'counter.producer.fixed_player_effect','effect.choice.optional_fixed_mana_payment','trigger.source.fixed_maintenance','zone.change.destination_replacement')


def compile_alternative_mana_upkeep(text):
    match=re.fullmatch(r'Cumulative upkeep \{(?P<first>[WUBRG])\} or \{(?P<second>[WUBRG])\}\.?',text,re.I)
    if match is None:return None
    first,second=match['first'].upper(),match['second'].upper()
    return CumulativeAlternativeManaSpec((first,second)) if first!=second else None


# --- cumulative_eff_upkeep ---

CUMULATIVE_EFFECT_COST_CAPABILITY='counter.producer.cumulative_upkeep_effect_costs'

@dataclass(frozen=True,slots=True)
class UpkeepEffectCostSpec:
    kind: str
    unit_amount: int = 1
    color: str | None = None
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version)is not int or self.schema_version!=1 or type(self.unit_amount)is not int or self.unit_amount<1:
            raise ValueError('Effect upkeep cost requires descriptor one and a positive unit amount')
        if self.kind=='add_mana':
            if type(self.color)is not str or self.color not in 'WUBRGC' or len(self.color)!=1:
                raise ValueError('Mana-benefit upkeep cost needs one fixed mana color')
        elif self.kind=='opponent_life_gain':
            if self.color is not None:raise ValueError('Life-benefit upkeep cost cannot carry mana')
        else:raise ValueError('Effect upkeep cost action is unrepresented')

    def to_dict(self):
        return {'schema_version':self.schema_version,'kind':self.kind,'unit_amount':self.unit_amount,'color':self.color}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'schema_version','kind','unit_amount','color'}:
            raise ValueError('Effect upkeep cost descriptor fields are malformed')
        return cls(**value)

    def total(self,age):
        if type(age)is not int or age<0:raise ValueError('Committed age count must be a nonnegative integer')
        return self.unit_amount*age

    def recipient_allowed(self,recipient,*,actor,active_seats,denied_life_players=()):
        if type(recipient)is not str or type(actor)is not str or actor not in active_seats or recipient not in active_seats:
            return False
        return recipient==actor if self.kind=='add_mana' else recipient!=actor and recipient not in denied_life_players

    def occurrence(self,recipient,*,actor,active_seats,denied_life_players=()):
        if not self.recipient_allowed(recipient,actor=actor,active_seats=active_seats,denied_life_players=denied_life_players):
            raise ValueError('Effect upkeep cost recipient is not eligible')
        return (self.kind,recipient,self.unit_amount,self.color)

    def effect(self):
        return {'op':'offer_optional_mana_payment','schema_version':10,'player':'$controller','source':'$source.zone_object','upkeep_effect_cost':self.to_dict()}

    @classmethod
    def from_effect(cls,value,*,actor='$controller',source='$source.zone_object'):
        if not isinstance(value,Mapping) or set(value)!={'op','schema_version','player','source','upkeep_effect_cost'} or value['op']!='offer_optional_mana_payment' or type(value['schema_version'])is not int or value['schema_version']!=10 or value['player']!=actor or value['source']!=source:
            raise ValueError('Effect upkeep cost requires its bound version-ten wrapper')
        return cls.from_dict(value['upkeep_effect_cost'])

    @property
    def capabilities(self):
        benefit=('mana.production.fixed_resolution',) if self.kind=='add_mana' else ('life.change.effect','life.gain.prohibition.static')
        return (CUMULATIVE_EFFECT_COST_CAPABILITY,'counter.producer.fixed_player_effect','effect.choice.optional_fixed_mana_payment','trigger.source.fixed_maintenance','zone.change.destination_replacement',*benefit)


def compile_effect_cost_upkeep(text):
    mana=re.fullmatch(r'Cumulative upkeep[—–]\s*Add \{(?P<color>[WUBRGC])\}\.?',text,re.I)
    if mana is not None:return UpkeepEffectCostSpec('add_mana',color=mana['color'].upper())
    life=re.fullmatch(r'Cumulative upkeep[—–]\s*An opponent gains (?P<amount>[1-9]\d*) life\.?',text,re.I)
    return UpkeepEffectCostSpec('opponent_life_gain',unit_amount=int(life['amount'])) if life is not None else None


# --- cumulative_gy_upkeep ---

CAPABILITY = 'counter.producer.cumulative_upkeep_graveyard_library'
COST_CAPABILITY = 'cost.graveyard_to_library.grouped'
COST_FIELD = 'upkeep_graveyard_library_cost'
STATE_FIELD = 'graveyard_cost_state'
WRAPPER_VERSION = 11


@dataclass(frozen=True, slots=True)
class GraveyardLibraryCostUnit:
    graveyard_owner: str
    card_refs: tuple[str, ...]

    def __post_init__(self):
        if (type(self.graveyard_owner) is not str or not self.graveyard_owner
                or not isinstance(self.card_refs, tuple) or not self.card_refs
                or any(type(ref) is not str or not ref for ref in self.card_refs)
                or len(set(self.card_refs)) != len(self.card_refs)):
            raise ValueError('A graveyard cost unit requires one owner and distinct public cards')


@dataclass(frozen=True, slots=True)
class GraveyardLibraryCostSpec:
    unit_size: int = 2
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or type(self.unit_size) is not int or self.unit_size <= 0):
            raise ValueError('A grouped graveyard cost requires a positive fixed size')

    def to_dict(self):
        return {'schema_version': self.schema_version, 'unit_size': self.unit_size}

    @classmethod
    def from_dict(cls, value):
        fields = _native_codecs.decode_graveyard_library_cost_spec(value)
        if fields is None:
            raise ValueError('Grouped graveyard costs have a closed specification')
        return cls(**fields)

    def total_cards(self, age):
        if type(age) is not int or age < 0:
            raise ValueError('An upkeep age must be a nonnegative integer')
        return age * self.unit_size

    def effect(self):
        if self.unit_size != 2:
            raise ValueError('The current upkeep production represents two-card graveyard units')
        return {'op': 'offer_optional_mana_payment', 'schema_version': WRAPPER_VERSION,
                'player': '$controller', 'source': '$source.zone_object', COST_FIELD: self.to_dict()}

    @classmethod
    def from_effect(cls, value, *, actor='$controller', source='$source.zone_object'):
        if (not isinstance(value, Mapping) or set(value) != {'op', 'schema_version', 'player', 'source', COST_FIELD}
                or value['op'] != 'offer_optional_mana_payment' or type(value['schema_version']) is not int
                or value['schema_version'] != WRAPPER_VERSION or value['player'] != actor or value['source'] != source):
            raise ValueError('Grouped graveyard upkeep requires its closed version-eleven wrapper')
        spec = cls.from_dict(value[COST_FIELD])
        if spec.unit_size != 2:
            raise ValueError('Grouped graveyard upkeep requires two-card units')
        return spec

    @property
    def capabilities(self):
        return (CAPABILITY, COST_CAPABILITY, 'counter.producer.fixed_player_effect',
                'effect.choice.optional_fixed_mana_payment', 'trigger.source.fixed_maintenance',
                'zone.change.destination_replacement')

    def available_units(self, graveyards):
        pools = _graveyards(graveyards)
        return sum(len(refs) // self.unit_size for refs in pools.values())

    def can_pay(self, age, graveyards):
        self.total_cards(age)
        return self.available_units(graveyards) >= age

    def validate_units(self, age, units, graveyards):
        self.total_cards(age); pools = _graveyards(graveyards)
        if (not isinstance(units, tuple) or len(units) != age
                or any(not isinstance(unit, GraveyardLibraryCostUnit) for unit in units)):
            raise ValueError('The entire set of per-age graveyard cost choices is required')
        selected = set()
        for unit in units:
            if (len(unit.card_refs) != self.unit_size or unit.graveyard_owner not in pools
                    or not set(unit.card_refs) <= set(pools[unit.graveyard_owner])
                    or selected.intersection(unit.card_refs)):
                raise ValueError('A cost unit has wrong graveyard, size, stale or reused cards')
            selected.update(unit.card_refs)
        return units


def _graveyards(value):
    if not isinstance(value, Mapping):
        raise ValueError('Public graveyard pools must be owner-scoped')
    result = {}; seen = set()
    for owner, refs in value.items():
        if (type(owner) is not str or not owner or not isinstance(refs, tuple)
                or any(type(ref) is not str or not ref for ref in refs)
                or len(set(refs)) != len(refs) or seen.intersection(refs)):
            raise ValueError('Graveyard pools require distinct public references and known owners')
        result[owner] = refs; seen.update(refs)
    return result


def compile_graveyard_library_upkeep(text):
    import re
    if re.fullmatch(r"Cumulative upkeep[—–]\s*Put two cards from a single graveyard on the bottom of their owner's library\.?", text, re.I):
        return GraveyardLibraryCostSpec()
    return None
