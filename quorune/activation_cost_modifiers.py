from __future__ import annotations

"""Immutable static activation-cost predicates and ordered mana prices."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .characteristic_fragments import (
    CharacteristicQuantityReduction, CharacteristicQuantityScope, CharacteristicQuantitySpec,
    characteristic_quantity_capabilities,
)
from .continuous_conditions import (
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact,
)
from .object_predicate import ObjectQuerySpec, object_query_capabilities
from .public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec
from .target_cost_subject import TargetCostSubjectSpec
from .power_up_model import (
    MANA_KEYS, apply_ordinary_mana_reduction, reduce_power_up_requirements,
    stock_frozen_mana_reads, stock_mana_fields,
)
from .native_rules import native as _native
from .replacement.immutable import FrozenMap, thaw_value
from .activation_target_values import TargetActivationReduction, TARGET_ACTIVATION_VALUE_CAPABILITY


ACTIVATION_GENERIC_COST_CAPABILITY = 'activation.mana_cost.static_generic'
ACTIVATION_GENERIC_COST_HANDLER = 'modification.activation-cost.fixed-generic.v1'
ACTIVATION_GENERIC_COST_EVENT = 'activation.mana_cost.modify'
ABILITY_LOCAL_MANA_REDUCTION_CAPABILITY = 'activation.mana_cost.ability_local_public_count'
ABILITY_LOCAL_PUBLIC_VALUE_CAPABILITY = 'activation.mana_cost.ability_local_public_value'
OPPONENT_CONTROLLED_ACTIVATION_CAPABILITY = 'activation.mana_cost.opponent_controlled_count'


class ActivationManaCostData(Protocol):
    mana: Mapping[str, int]
    announced_x_symbols: int | None
    generic_reduction_per_legendary_creature: int


def _controlled_battlefield_count(quantity: Any) -> bool:
    return (isinstance(quantity, CharacteristicQuantitySpec) and quantity.schema_version == 1
            and quantity.scope is CharacteristicQuantityScope.CONTROLLER_ZONE
            and quantity.query is not None and quantity.query.zones == ('battlefield',)
            and not quantity.exclude_attached_object)


@dataclass(frozen=True, slots=True)
class ConditionalActivationReduction:
    generic: int
    condition: FixedPublicStateConditionSpec

    def __post_init__(self) -> None:
        if type(self.generic) is not int or self.generic <= 0:
            raise ValueError('Conditional activation reduction requires positive generic mana')
        condition = self.condition
        if not isinstance(condition, FixedPublicStateConditionSpec) or not (
            condition.kind is FixedPublicStateConditionKind.CONTROLLER_TURN
            or condition.kind is FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST
            and _controlled_battlefield_count(condition.quantity)
            or condition.kind is FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST
            and condition.fact is FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_MANA_VALUES
        ):
            raise ValueError('Conditional activation reduction requires a closed current public condition')

    def to_dict(self) -> dict[str, Any]:
        return {'schema_version': 1, 'generic': self.generic, 'condition': self.condition.to_dict()}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ConditionalActivationReduction:
        if (set(value) != {'schema_version', 'generic', 'condition'}
                or type(value['schema_version']) is not int or value['schema_version'] != 1):
            raise ValueError('Conditional activation reduction fields are incomplete or unknown')
        return cls(value['generic'], FixedPublicStateConditionSpec.from_dict(value['condition']))


@dataclass(frozen=True, slots=True)
class OpponentControlledActivationReduction:
    """One opponent individually controls enough current nonbasic lands."""
    generic: int
    minimum: int
    opponent_controlled_query: ObjectQuerySpec = ObjectQuerySpec(
        zones=('battlefield',), types_all=('land',), excluded_supertypes=('basic',))

    def __post_init__(self):
        if (type(self.generic) is not int or self.generic < 1
                or type(self.minimum) is not int or not 1 <= self.minimum <= 10
                or self.opponent_controlled_query != ObjectQuerySpec(
                    zones=('battlefield',), types_all=('land',), excluded_supertypes=('basic',))):
            raise ValueError('Opponent activation reduction requires its closed nonbasic-land threshold')

    def to_dict(self):
        return {'schema_version': 4, 'generic': self.generic, 'minimum': self.minimum,
                'opponent_controlled_query': self.opponent_controlled_query.to_dict()}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping)
                or set(value) != {'schema_version', 'generic', 'minimum', 'opponent_controlled_query'}
                or type(value['schema_version']) is not int or value['schema_version'] != 4):
            raise ValueError('Opponent activation reduction requires its complete version-four fields')
        return cls(value['generic'], value['minimum'], ObjectQuerySpec.from_dict(value['opponent_controlled_query']))


@dataclass(frozen=True, slots=True)
class AbilityLocalPublicManaAdjustment:
    """A closed public condition reduces mana, or hand size increases generic."""

    mana: FrozenMap
    direction: str
    condition: FixedPublicStateConditionSpec | None = None
    quantity: CharacteristicQuantitySpec | None = None

    def __post_init__(self):
        mana = reduce_power_up_requirements(self.mana, {})
        if not any(mana.values()):
            raise ValueError('Ability-local adjustment requires positive ordinary mana')
        if self.direction == 'reduce':
            if (self.quantity is not None or not isinstance(self.condition, FixedPublicStateConditionSpec)
                    or self.condition.kind not in {
                        FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_LEAST,
                        FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST,
                        FixedPublicStateConditionKind.CONTROLLER_DRAW_COUNT_AT_LEAST}):
                raise ValueError('Ability-local reduction requires a closed public hand or draw threshold')
        elif self.direction == 'increase':
            hand = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=('hand',)))
            if self.condition is not None or self.quantity != hand or any(mana[key] for key in MANA_KEYS[1:]):
                raise ValueError('Ability-local increase requires only generic mana per unqualified own hand card')
        else:
            raise ValueError('Ability-local adjustment direction is unsupported')
        object.__setattr__(self, 'mana', mana)

    def to_dict(self):
        return {'schema_version': 2, 'mana': dict(self.mana), 'direction': self.direction,
            'condition': self.condition.to_dict() if self.condition is not None else None,
            'quantity': self.quantity.to_dict() if self.quantity is not None else None}

    @classmethod
    def from_dict(cls, value):
        if (set(value) != {'schema_version', 'mana', 'direction', 'condition', 'quantity'}
                or type(value['schema_version']) is not int or value['schema_version'] != 2):
            raise ValueError('Ability-local public adjustment fields are incomplete or unknown')
        return cls(FrozenMap(value['mana']), value['direction'],
            FixedPublicStateConditionSpec.from_dict(value['condition']) if value['condition'] is not None else None,
            CharacteristicQuantitySpec.from_dict(value['quantity']) if value['quantity'] is not None else None)


@dataclass(frozen=True, slots=True)
class AbilityLocalRadReduction:
    """Reduce the generic activated price once per rad counter on its actor."""

    def to_dict(self):
        from .rad_counter_model import RAD_COUNTER
        return {"schema_version": 5, "per_player_counter": RAD_COUNTER}

    @classmethod
    def from_dict(cls, value):
        spec = cls()
        if (not isinstance(value, Mapping) or value != spec.to_dict()
                or type(value.get("schema_version")) is not int):
            raise ValueError("Ability-local rad reduction requires its exact public player counter")
        return spec


AbilityLocalManaReduction = (CharacteristicQuantitySpec | ConditionalActivationReduction
    | PublicCharacteristicAggregateSpec | AbilityLocalPublicManaAdjustment | TargetActivationReduction
    | OpponentControlledActivationReduction | AbilityLocalRadReduction)


def validate_ability_local_mana_reduction(quantity: AbilityLocalManaReduction) -> None:
    if isinstance(quantity, (ConditionalActivationReduction, AbilityLocalPublicManaAdjustment,
                             TargetActivationReduction, OpponentControlledActivationReduction, AbilityLocalRadReduction)):
        return
    if isinstance(quantity, PublicCharacteristicAggregateSpec):
        if quantity.schema_version != 1 or quantity.controller_relation != 'source_controller':
            raise ValueError('Ability-local aggregate requires current controlled battlefield objects')
        return
    if (not isinstance(quantity, CharacteristicQuantitySpec) or quantity.multiplier != 1
            or quantity.offset or quantity.exclude_attached_object):
        raise ValueError('Ability-local mana reduction requires an unscaled public quantity')
    if quantity.scope is CharacteristicQuantityScope.SOURCE_COUNTER and quantity.schema_version == 1:
        return
    if (quantity.scope is CharacteristicQuantityScope.CONTROLLER_ZONE and quantity.query is not None
            and (quantity.schema_version == 1 and quantity.query.zones in {('battlefield',), ('graveyard',)}
                or quantity.schema_version == 2 and not quantity.exclude_source
                and quantity.reduction is CharacteristicQuantityReduction.DISTINCT_BASIC_LAND_TYPES)):
        return
    raise ValueError('Ability-local reduction requires a represented controlled or source count')


def ability_local_mana_reduction_from_dict(value: Mapping[str, Any]) -> AbilityLocalManaReduction:
    if not isinstance(value, Mapping):
        raise ValueError('Ability-local mana reduction must be a descriptor')
    if "per_player_counter" in value or value.get("schema_version") == 5:
        reduction = AbilityLocalRadReduction.from_dict(value)
    elif 'opponent_controlled_query' in value:
        reduction = OpponentControlledActivationReduction.from_dict(value)
    elif 'target_metric' in value:
        reduction = TargetActivationReduction.from_dict(value)
    elif 'direction' in value or 'mana' in value:
        reduction = AbilityLocalPublicManaAdjustment.from_dict(value)
    elif 'condition' in value or 'generic' in value:
        reduction = ConditionalActivationReduction.from_dict(value)
    elif 'characteristic' in value:
        reduction = PublicCharacteristicAggregateSpec.from_dict(value)
    else:
        reduction = CharacteristicQuantitySpec.from_dict(value)
    validate_ability_local_mana_reduction(reduction)
    return reduction


def ability_local_reduction_origin_is_supported(zones, discard_source, reduction) -> bool:
    if isinstance(reduction, OpponentControlledActivationReduction):
        return zones == ('graveyard',) and discard_source is False
    return (zones == ('battlefield',) or zones == ('hand',) and discard_source is True
            and _controlled_battlefield_count(reduction) and not reduction.exclude_source)


def ability_local_mana_reduction_capabilities(reduction: AbilityLocalManaReduction, zone: str) -> tuple[str, ...]:
    if isinstance(reduction, OpponentControlledActivationReduction):
        return tuple(sorted({OPPONENT_CONTROLLED_ACTIVATION_CAPABILITY, ABILITY_LOCAL_PUBLIC_VALUE_CAPABILITY,
                             *object_query_capabilities(reduction.to_dict())}))
    if isinstance(reduction, TargetActivationReduction):return (TARGET_ACTIVATION_VALUE_CAPABILITY,)
    if isinstance(reduction, AbilityLocalRadReduction):
        from .rad_counter_model import RAD_CAPABILITY
        return (ABILITY_LOCAL_PUBLIC_VALUE_CAPABILITY, RAD_CAPABILITY)
    if isinstance(reduction, CharacteristicQuantitySpec) and zone == 'battlefield':
        return (ABILITY_LOCAL_MANA_REDUCTION_CAPABILITY,)
    raw = reduction.to_dict()
    aggregate = reduction.capability_dependencies if isinstance(reduction, PublicCharacteristicAggregateSpec) else ()
    return tuple(sorted({ABILITY_LOCAL_PUBLIC_VALUE_CAPABILITY, *object_query_capabilities(raw),
                         *characteristic_quantity_capabilities(raw), *aggregate}))


def base_activation_requirements(
    ability: ActivationManaCostData, *, legendary_creatures: int = 0, announced_x: int = 0,
) -> dict[str, int]:
    """Preserve the established base fee and standalone legendary discount."""
    result = {'GENERIC': int(ability.mana.get('GENERIC', 0))}
    if type(announced_x) is not int or announced_x < 0:
        raise ValueError('Announced activation X must be a nonnegative integer')
    if ability.announced_x_symbols is not None:
        result['GENERIC'] += ability.announced_x_symbols * announced_x
    for color in 'WUBRGC':
        result[color] = int(ability.mana.get(color, 0))
    if ability.generic_reduction_per_legendary_creature:
        reduction = ability.generic_reduction_per_legendary_creature * max(0, legendary_creatures)
        result['GENERIC'] = max(0, result['GENERIC'] - reduction)
    return result


OTHER_EQUIPMENT_ACTIVATION_SUBJECT = 'other_equipment'
OTHER_EQUIPMENT_ACTIVATION_PREDICATE = ObjectQuerySpec(zones=('battlefield',), subtypes_all=('equipment',))


@dataclass(frozen=True, slots=True)
class FixedActivationCostModifierSpec:
    generic_adjustment: int
    predicate: ObjectQuerySpec = ObjectQuerySpec()
    subject_relation: str = 'query'
    controller_relation: str = 'any'
    ability_scope: str = 'all'
    minimum_mana: int = 0
    schema_version: int = 1
    target_condition: TargetCostSubjectSpec | None = None
    source_is_provider: bool = False
    multiplier: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (1, 2, 3):
            raise ValueError('Unsupported activation-cost modifier schema')
        if type(self.source_is_provider) is not bool:
            raise ValueError('Activation modifier source identity flag must be boolean')
        if self.schema_version != 3 and self.multiplier is not None:
            raise ValueError('Historical activation modifiers reserve public multipliers')
        if self.schema_version == 3:
            if not isinstance(self.multiplier, Mapping) or self.target_condition is not None or self.source_is_provider:
                raise ValueError('Public quantity activation modifiers require only a multiplier')
            if self.generic_adjustment >= 0:
                raise ValueError('Public quantity activation modifiers reduce generic mana')
            object.__setattr__(self, 'multiplier', FrozenMap(self.multiplier))
        elif self.schema_version == 1:
            if self.target_condition is not None or self.source_is_provider:
                raise ValueError('Historical activation modifiers reserve target conditions')
        elif not isinstance(self.target_condition, TargetCostSubjectSpec):
            raise ValueError('Target-dependent activation modifier requires its typed subject')
        if type(self.generic_adjustment) is not int or not self.generic_adjustment:
            raise ValueError('Activation-cost adjustments must be nonzero integers')
        if type(self.minimum_mana) is not int or self.minimum_mana not in (0, 1):
            raise ValueError('Activation-cost reductions support per-effect minima zero or one')
        if self.generic_adjustment > 0 and self.minimum_mana:
            raise ValueError('Cost increases do not impose a reduction minimum')
        if self.subject_relation not in {'query', 'any', 'enchanted_object', OTHER_EQUIPMENT_ACTIVATION_SUBJECT}:
            raise ValueError('Unsupported activation-cost source relation')
        if self.controller_relation not in {'any', 'source_controller', 'source_opponents'}:
            raise ValueError('Unsupported activation-cost controller relation')
        if self.ability_scope not in {'all', 'nonmana','equip','cycling', 'ninjutsu', 'boast'} or (self.ability_scope == 'boast' and self.schema_version != 3):
            raise ValueError('Unsupported activation-cost ability scope')
        if not isinstance(self.predicate, ObjectQuerySpec):
            raise ValueError('Activation-cost source predicates must be typed')
        if self.ability_scope == 'ninjutsu' and (
            self.schema_version != 1 or self.subject_relation != 'any'
            or self.controller_relation != 'source_controller' or self.generic_adjustment >= 0 or self.minimum_mana
        ):
            raise ValueError('Ninjutsu applies only to the controller’s fixed generic reduction')
        if self.subject_relation == OTHER_EQUIPMENT_ACTIVATION_SUBJECT and (
            self.schema_version != 1 or self.controller_relation != 'source_controller'
            or self.ability_scope != 'equip' or self.generic_adjustment >= 0 or self.minimum_mana != 0
            or self.predicate != OTHER_EQUIPMENT_ACTIVATION_PREDICATE
        ):
            raise ValueError('Other Equipment applies only to an exact generic equip reduction')
        if self.subject_relation == 'any':
            if self.predicate != ObjectQuerySpec():
                raise ValueError('All-zone activation modifiers reserve their object predicate')
            return
        predicate = self.predicate
        closed = ObjectQuerySpec(zones=('battlefield',),
            types_all=predicate.types_all, types_any=predicate.types_any,
            excluded_types=predicate.excluded_types, subtypes_all=predicate.subtypes_all,
            subtypes_any=predicate.subtypes_any, colors_all=predicate.colors_all,
            colors_any=predicate.colors_any, colorless=predicate.colorless, token=predicate.token)
        if predicate != closed:
            raise ValueError('Activation modifiers require a closed public battlefield predicate')

    def to_dict(self) -> dict[str, Any]:
        value = {'schema_version': self.schema_version,
            'generic_adjustment': self.generic_adjustment, 'minimum_mana': self.minimum_mana,
            'subject_relation': self.subject_relation, 'controller_relation': self.controller_relation,
            'ability_scope': self.ability_scope, 'predicate': self.predicate.to_dict()}
        if self.schema_version == 2:
            value.update(target_condition=self.target_condition.to_dict(), source_is_provider=self.source_is_provider)
        if self.schema_version == 3:
            value['multiplier'] = thaw_value(self.multiplier)
        return value

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> FixedActivationCostModifierSpec:
        fields = {'schema_version', 'generic_adjustment', 'minimum_mana',
            'subject_relation', 'controller_relation', 'ability_scope', 'predicate'}
        if isinstance(value, Mapping) and value.get('schema_version') == 2:
            fields |= {'target_condition', 'source_is_provider'}
        if isinstance(value, Mapping) and value.get('schema_version') == 3:
            fields.add('multiplier')
        if not isinstance(value, Mapping) or set(value) != fields:
            raise ValueError('Activation-cost modifier fields are closed')
        data = {**dict(value), 'predicate': ObjectQuerySpec.from_dict(value['predicate'])}
        if value['schema_version'] == 2:
            data['target_condition'] = TargetCostSubjectSpec.from_dict(value['target_condition'])
        return cls(**data)


TARGETED_ACTIVATION_COST_HANDLER = 'modification.activation-cost.targeted-generic.v2'
TARGETED_ACTIVATION_COST_CAPABILITY = 'activation.mana_cost.target_dependent_generic'
PUBLIC_QUANTITY_ACTIVATION_COST_HANDLER = 'modification.activation-cost.public-quantity.v3'
PUBLIC_QUANTITY_ACTIVATION_COST_CAPABILITY = 'activation.mana_cost.public_quantity'


@dataclass(frozen=True, slots=True)
class ActivationCostModifierSource:
    component_id: str
    spec: FixedActivationCostModifierSpec
    eligible_refs: tuple[str, ...] | None = None

    def __post_init__(self):
        if type(self.component_id) is not str or not self.component_id or not isinstance(self.spec, FixedActivationCostModifierSpec):
            raise ValueError('Activation cost source requires typed component identity')
        if self.eligible_refs is not None and (not isinstance(self.eligible_refs, tuple)
                or any(type(ref) is not str or not ref for ref in self.eligible_refs)
                or len(set(self.eligible_refs)) != len(self.eligible_refs)):
            raise ValueError('Activation cost source requires distinct current target references')
        if (self.spec.schema_version == 1) != (self.eligible_refs is None):
            raise ValueError('Activation target references must match the modifier version')

    def applies(self, targets):
        return self.eligible_refs is None or bool(set(targets).intersection(self.eligible_refs))


@dataclass(frozen=True, slots=True)
class ActivationManaReduction:
    mana: FrozenMap
    minimum_mana: int = 0

    def __post_init__(self) -> None:
        mana = reduce_power_up_requirements(self.mana, {})
        if type(self.minimum_mana) is not int or self.minimum_mana not in (0, 1):
            raise ValueError('Mana reduction minimum must be zero or one')
        if self.minimum_mana and any(mana[key] for key in MANA_KEYS[1:]):
            raise ValueError('Minimum-one reductions must reduce only generic mana')
        object.__setattr__(self, 'mana', mana)


@dataclass(frozen=True, slots=True)
class ActivationCostPrice:
    order: str
    requirements: FrozenMap


_NATIVE_PRICES = getattr(_native, 'stock_ordinary_activation_prices', None)
_FIXED_PRICE_FIELDS = (
    FixedActivationCostModifierSpec.generic_adjustment, FixedActivationCostModifierSpec.minimum_mana,
)
_OWN_PRICE_FIELDS = (ActivationManaReduction.mana, ActivationManaReduction.minimum_mana)


def _stock_price_steps(modifiers, own_reductions) -> bool:
    if type(modifiers) is not tuple or type(own_reductions) is not tuple:
        return False
    if modifiers:
        fields = vars(FixedActivationCostModifierSpec)
        if ('__getattribute__' in fields or '__getattr__' in fields
                or fields.get('generic_adjustment') is not _FIXED_PRICE_FIELDS[0]
                or fields.get('minimum_mana') is not _FIXED_PRICE_FIELDS[1]):
            return False
    if own_reductions:
        fields = vars(ActivationManaReduction)
        if ('__getattribute__' in fields or '__getattr__' in fields
                or fields.get('mana') is not _OWN_PRICE_FIELDS[0]
                or fields.get('minimum_mana') is not _OWN_PRICE_FIELDS[1]):
            return False
        return stock_frozen_mana_reads()
    return True


def _reduce_price(
    requirements, reduction: ActivationManaReduction, snow_payment: int, *, admitted: bool,
):
    before_generic = requirements['GENERIC']
    other_mana = snow_payment + sum(requirements[key] for key in MANA_KEYS[1:])
    if admitted:
        apply_ordinary_mana_reduction(requirements, reduction.mana)
    else:
        requirements = dict(reduce_power_up_requirements(requirements, reduction.mana))
    minimum_generic = max(0, reduction.minimum_mana - other_mana)
    requirements['GENERIC'] = max(requirements['GENERIC'], min(before_generic, minimum_generic))
    return requirements if admitted else FrozenMap(requirements)


def activation_cost_prices(
    requirements: Mapping[str, int],
    modifiers: Sequence[FixedActivationCostModifierSpec],
    *,
    own_reductions: Sequence[ActivationManaReduction] = (),
    snow_payment: int = 0,
) -> tuple[ActivationCostPrice, ...]:
    """Add taxes, then retain each legal price from the two reducer group orders.

    For flat generic minima zero/one and ordinary unrestricted mana reductions,
    the order can change only whether the final generic component reaches zero
    or stops at one. Each group order is executable; equivalent prices collapse.
    """
    if type(snow_payment) is not int or snow_payment < 0:
        raise ValueError('Snow payment must be a nonnegative integer')
    if _NATIVE_PRICES is not None and _stock_price_steps(modifiers, own_reductions):
        fields = stock_mana_fields(requirements)
        if fields is not None:
            native = _NATIVE_PRICES(fields, modifiers, own_reductions, snow_payment, FrozenMap,
                                    ActivationManaReduction, FixedActivationCostModifierSpec)
            if native is not None:
                return tuple(ActivationCostPrice(order, FrozenMap(price)) for order, price in native)
    if any(not isinstance(value, FixedActivationCostModifierSpec) for value in modifiers):
        raise ValueError('Activation-cost modifiers must be typed')
    if any(not isinstance(value, ActivationManaReduction) for value in own_reductions):
        raise ValueError('Activation mana reductions must be typed')
    base = reduce_power_up_requirements(requirements, {})
    tax = sum(max(0, spec.generic_adjustment) for spec in modifiers)
    if tax or type(tax) is not int:
        base = FrozenMap({**base, 'GENERIC': base['GENERIC'] + tax})
    reductions = tuple(own_reductions) + tuple(
        ActivationManaReduction(FrozenMap({'GENERIC': -spec.generic_adjustment}), spec.minimum_mana)
        for spec in modifiers if spec.generic_adjustment < 0)
    if not reductions:
        return (ActivationCostPrice('minimum_first', base),)

    minimum = tuple(value for value in reductions if value.minimum_mana)
    unrestricted = tuple(value for value in reductions if not value.minimum_mana)
    # Custom mappings or subclasses can expose different values on later reads.
    admitted = (type(requirements) in (dict, FrozenMap) and type(tax) is int
                and all(type(value) is ActivationManaReduction for value in reductions))
    orders = [('minimum_first', minimum + unrestricted)]
    if minimum and unrestricted or not admitted:
        orders.append(('unrestricted_first', unrestricted + minimum))
    result = []
    for name, ordered in orders:
        price = dict(base) if admitted else base
        for reduction in ordered:
            price = _reduce_price(price, reduction, snow_payment, admitted=admitted)
        if admitted:
            price = FrozenMap(price)
        if not result or price != result[0].requirements:
            result.append(ActivationCostPrice(name, price))
    return tuple(result)
