from __future__ import annotations

"""CR603.8 immutable public-state subscription; no pending latch state."""

from dataclasses import dataclass
from typing import Mapping
from .continuous_conditions import FixedPublicStateConditionSpec,FixedPublicStateConditionKind as K
from .characteristic_fragments import CharacteristicQuantityScope,CharacteristicQuantitySpec
from .object_predicate import ObjectQuerySpec
from .target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison

STATE_TRIGGER_CAPABILITY='trigger.state.fixed_public_condition'
STATE_TRIGGER_MECHANIC='fixed-public-state-trigger'
STATE_TRIGGER_EVENT='state.condition'
STATE_TRIGGER_FIELD='fixed_public_state_trigger'
STATE_TRIGGER_IDENTITY='state_trigger_source_identity'
SOURCE_COUNTER_EXILE_VERSION = 3
SOURCE_COUNTER_EXILE_CAPABILITY = "trigger.state.source_incarnation_counter_exile"
SOURCE_CHARGE_WIN_VERSION = 5
SOURCE_CHARGE_WIN_CAPABILITY = "trigger.state.source_charge_counter_win"
NO_LEGENDARY_VAMPIRE_EXILE_VERSION = 6
PAGE_EXILE_VERSION = 7
OPPONENT_CREATURE_POWER_VERSION = 8
ANY_PLAYER_EMPTY_HAND_VERSION = 9
OPPONENT_LIFE_AT_MOST_VERSION = 10
CONTROLLER_LIFE_AT_MOST_VERSION = 11


def any_player_empty_hand_condition() -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(K.ANY_PLAYER_HAND_COUNT_AT_MOST, amount=0)


def opponent_life_at_most_condition(amount: int) -> FixedPublicStateConditionSpec:
    if type(amount) is not int or amount < 0:
        raise ValueError("Opponent life state trigger requires a nonnegative integer")
    return FixedPublicStateConditionSpec(K.OPPONENT_LIFE_AT_MOST, amount=amount)


def controller_life_at_most_condition(amount: int) -> FixedPublicStateConditionSpec:
    if type(amount) is not int or amount < 0:
        raise ValueError("Controller life state trigger requires a nonnegative integer")
    return FixedPublicStateConditionSpec(K.CONTROLLER_LIFE_AT_MOST, amount=amount)


def latent_enchantment_intervening_condition() -> dict:
    from .continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD
    return {
        "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
        "op": "truthy",
        "value": True,
        "condition": FixedPublicStateConditionSpec(
            K.SOURCE_MATCHES_QUERY,
            schema_version=2,
            predicate=ObjectQuerySpec(zones=("battlefield",), types_all=("enchantment",)),
        ).to_dict(),
    }


def page_threshold():
    return FixedPublicStateConditionSpec(K.SOURCE_COUNTER_AT_LEAST, amount=4, counter_name="page")


def no_legendary_vampire_condition() -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        K.QUERY_COUNT_AT_MOST,
        amount=0,
        schema_version=2,
        quantity=CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(
                zones=("battlefield",),
                supertypes_all=("legendary",),
                subtypes_all=("vampire",),
            ),
        ),
    )


def source_incarnation_threshold():
    return FixedPublicStateConditionSpec(K.SOURCE_COUNTER_AT_LEAST, amount=9, counter_name="incarnation")


def source_charge_win_threshold():
    return FixedPublicStateConditionSpec(K.SOURCE_COUNTER_AT_LEAST, amount=20, counter_name="charge")


SOURCE_POWER_SACRIFICE_VERSION = 4
SOURCE_POWER_SACRIFICE_CAPABILITY = "trigger.state.source_power_sacrifice"


def source_power_threshold(amount: int) -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        K.SOURCE_MATCHES_QUERY, schema_version=2,
        predicate=ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, amount,
            ),
        ),
    )


def _validate_source_power_condition(condition):
    query = getattr(condition, "predicate", None)
    numeric = query.numeric_characteristic if query is not None else None
    if numeric is None or condition != source_power_threshold(numeric.value):
        raise ValueError("Source power state trigger requires the current source power lower bound")


def _validate_condition(condition):
    if not isinstance(condition,FixedPublicStateConditionSpec):raise ValueError('State trigger requires a typed public condition')
    if condition.kind in {K.ALL,K.ANY}:
        for child in condition.terms:_validate_condition(child)
        return
    if condition.kind is K.CONTROLLER_CREATURE_NUMERIC_EXISTS:return
    quantity=condition.quantity
    if (condition.kind not in {K.QUERY_COUNT_AT_LEAST,K.QUERY_COUNT_AT_MOST}
            or quantity is None or quantity.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
            or quantity.query is None or quantity.query.zones!=('battlefield',)):
        raise ValueError('State trigger condition is outside current controlled battlefield queries')


def _validate_global_empty_condition(condition):
    if (not isinstance(condition,FixedPublicStateConditionSpec)
            or condition.kind is not K.QUERY_COUNT_AT_MOST or condition.amount != 0
            or condition.quantity is None or condition.quantity.query is None):
        raise ValueError('Global state trigger requires one closed empty battlefield domain')
    quantity = condition.quantity
    types = quantity.query.types_all
    if (types not in ((),('artifact',),('battle',),('creature',),('enchantment',),('land',),('planeswalker',))
            or quantity.query != ObjectQuerySpec(zones=('battlefield',),types_all=types)
            or quantity != CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.ALL_ZONES,query=quantity.query)):
        raise ValueError('Global state trigger cannot change zone, ownership, type domain or source exclusion')


@dataclass(frozen=True,slots=True)
class PublicStateTriggerSpec:
    condition: FixedPublicStateConditionSpec | None = None
    schema_version: int=1
    opponent_power_at_least: int | None = None

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version not in (
            1, 2, SOURCE_COUNTER_EXILE_VERSION, SOURCE_POWER_SACRIFICE_VERSION,
            SOURCE_CHARGE_WIN_VERSION, NO_LEGENDARY_VAMPIRE_EXILE_VERSION, PAGE_EXILE_VERSION,
            OPPONENT_CREATURE_POWER_VERSION, ANY_PLAYER_EMPTY_HAND_VERSION,
            OPPONENT_LIFE_AT_MOST_VERSION, CONTROLLER_LIFE_AT_MOST_VERSION,
        ):
            raise ValueError('State trigger requires a represented condition version')
        if self.schema_version == OPPONENT_CREATURE_POWER_VERSION:
            if self.condition is not None or type(self.opponent_power_at_least) is not int or self.opponent_power_at_least < 0:
                raise ValueError('Opponent creature power state trigger requires a nonnegative integer and no condition')
            return
        if self.opponent_power_at_least is not None or self.condition is None:
            raise ValueError('State trigger condition version cannot carry opponent_power_at_least')
        if self.schema_version == 1:
            _validate_condition(self.condition)
        elif self.schema_version == 2:
            _validate_global_empty_condition(self.condition)
        elif self.schema_version == SOURCE_POWER_SACRIFICE_VERSION:
            _validate_source_power_condition(self.condition)
        elif self.schema_version == SOURCE_CHARGE_WIN_VERSION:
            if self.condition != source_charge_win_threshold():
                raise ValueError("Source counter win requires twenty or more current charge counters")
        elif self.schema_version == PAGE_EXILE_VERSION:
            if self.condition != page_threshold():
                raise ValueError("Page exile requires four or more page counters on its source")
        elif self.schema_version == NO_LEGENDARY_VAMPIRE_EXILE_VERSION:
            if self.condition != no_legendary_vampire_condition():
                raise ValueError("No-legendary-Vampire exile requires the exact zero-controlled query")
        elif self.schema_version == ANY_PLAYER_EMPTY_HAND_VERSION:
            if self.condition != any_player_empty_hand_condition():
                raise ValueError("Empty-hand state trigger requires any player having zero cards in hand")
        elif self.schema_version == OPPONENT_LIFE_AT_MOST_VERSION:
            if (self.condition.kind is not K.OPPONENT_LIFE_AT_MOST
                    or type(self.condition.amount) is not int or self.condition.amount < 0
                    or self.condition != opponent_life_at_most_condition(self.condition.amount)):
                raise ValueError("Opponent life state trigger requires a nonnegative life threshold")
        elif self.schema_version == CONTROLLER_LIFE_AT_MOST_VERSION:
            if (self.condition.kind is not K.CONTROLLER_LIFE_AT_MOST
                    or type(self.condition.amount) is not int or self.condition.amount < 0
                    or self.condition != controller_life_at_most_condition(self.condition.amount)):
                raise ValueError("Controller life state trigger requires a nonnegative life threshold")
        elif self.condition != source_incarnation_threshold():
            raise ValueError("Source counter exile requires the live nine-incarnation threshold")

    def to_dict(self):
        if self.schema_version == OPPONENT_CREATURE_POWER_VERSION:
            return {'schema_version': self.schema_version, 'opponent_power_at_least': self.opponent_power_at_least}
        assert self.condition is not None
        return {'schema_version': self.schema_version, 'condition': self.condition.to_dict()}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping):
            raise ValueError('State trigger fields are closed')
        if value.get('schema_version') == OPPONENT_CREATURE_POWER_VERSION:
            if set(value) != {'schema_version', 'opponent_power_at_least'}:
                raise ValueError('State trigger fields are closed')
            return cls(None, OPPONENT_CREATURE_POWER_VERSION, value['opponent_power_at_least'])
        if set(value)!={'schema_version','condition'}:
            raise ValueError('State trigger fields are closed')
        return cls(FixedPublicStateConditionSpec.from_dict(value['condition']),value['schema_version'])

    def event_condition(self):
        base = {'field':STATE_TRIGGER_FIELD,'op':'truthy','value':True,'state_trigger':self.to_dict()}
        if self.schema_version in (
            OPPONENT_CREATURE_POWER_VERSION,
            ANY_PLAYER_EMPTY_HAND_VERSION,
            OPPONENT_LIFE_AT_MOST_VERSION,
            CONTROLLER_LIFE_AT_MOST_VERSION,
        ):
            return {'all': [base, latent_enchantment_intervening_condition()]}
        return base

    @classmethod
    def from_condition(cls,value):
        if isinstance(value, Mapping) and set(value) == {'all'}:
            clauses = value['all']
            if (isinstance(clauses, (list, tuple)) and len(clauses) == 2
                    and clauses[1] == latent_enchantment_intervening_condition()):
                spec = cls.from_condition(clauses[0])
                if spec.schema_version in (
                    OPPONENT_CREATURE_POWER_VERSION,
                    ANY_PLAYER_EMPTY_HAND_VERSION,
                    OPPONENT_LIFE_AT_MOST_VERSION,
                    CONTROLLER_LIFE_AT_MOST_VERSION,
                ):
                    return spec
            raise ValueError('State trigger requires its exact public subscription')
        if (not isinstance(value,Mapping) or set(value)!={'field','op','value','state_trigger'}
                or value['field']!=STATE_TRIGGER_FIELD or value['op']!='truthy' or value['value'] is not True):
            raise ValueError('State trigger requires its exact public subscription')
        return cls.from_dict(value['state_trigger'])

    @property
    def capabilities(self):
        if self.schema_version == OPPONENT_CREATURE_POWER_VERSION:
            return tuple(sorted({STATE_TRIGGER_CAPABILITY, 'trigger.placement.apnap',
                                 'condition.creature.fixed_numeric_exists'}))
        assert self.condition is not None
        from .characteristic_fragments import characteristic_quantity_capabilities
        from .object_predicate import object_query_capabilities
        numeric=any(c.kind is K.CONTROLLER_CREATURE_NUMERIC_EXISTS for c in self.condition.leaf_conditions())
        return tuple(sorted({STATE_TRIGGER_CAPABILITY,'trigger.placement.apnap',
            *characteristic_quantity_capabilities(self.condition.to_dict()),*object_query_capabilities(self.condition.to_dict()),
            *(('condition.creature.fixed_numeric_exists',) if numeric else ()),
            *((SOURCE_POWER_SACRIFICE_CAPABILITY,) if self.schema_version == SOURCE_POWER_SACRIFICE_VERSION else ())}))
