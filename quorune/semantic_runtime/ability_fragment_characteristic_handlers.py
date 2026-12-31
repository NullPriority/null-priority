from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..ability_fragments import (
    AllCreatureTypesCharacteristicDefinitionSpec,
    ColorlessCharacteristicDefinitionSpec,
    ConditionalKeywordSpec,
    CounterMaximumSpec,
    DynamicPowerToughnessSpec,
    QueryCharacteristicModifierSpec,
    QueryPowerToughnessDefinitionSpec,
    STATIC_COMPONENT_SCOPE_FRAGMENT_HANDLER_ID,
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    StaticAbilityFragment,
    StaticComponentScopeSpec,
    ToxicSpec,
)
from ..legend_rule_model import LEGEND_RULE_CAPABILITY, LEGEND_RULE_HANDLER, LegendRuleExemptionSpec
from ..trigger_participation import TriggerMultiplierSpec, WARD_MANA_AND_LIFE_CAPABILITY, WardSpec
from .ability_fragment_static_handlers import _fragment
from .component_registry import exact_fields
from .context import SemanticNodeError

PROWESS_FRAGMENT_HANDLER_ID = "ability.trigger.prowess.v1"
TRIGGER_MULTIPLIER_FRAGMENT_HANDLER_ID = (
    "ability.static.trigger-multiplier.v1"
)
WARD_FRAGMENT_HANDLER_ID = "ability.trigger.ward.v1"
WARD_NONMANA_FRAGMENT_HANDLER_ID = (
    "ability.trigger.ward.fixed-nonmana.v1"
)
WARD_SACRIFICE_FRAGMENT_HANDLER_ID = "ability.trigger.ward.fixed-sacrifice.v1"
TOXIC_FRAGMENT_HANDLER_ID = "ability.static.toxic.v1"
COUNTER_MAXIMUM_FRAGMENT_HANDLER_ID = "ability.static.counter-maximum.v1"
CONDITIONAL_KEYWORD_FRAGMENT_HANDLER_ID = (
    "ability.static.conditional-keyword.v1"
)
DYNAMIC_POWER_TOUGHNESS_FRAGMENT_HANDLER_ID = (
    "ability.static.dynamic-power-toughness.v1"
)
QUERY_CHARACTERISTIC_MODIFIER_FRAGMENT_HANDLER_ID = (
    "ability.static.query-characteristic-modifier.v1"
)
QUERY_POWER_TOUGHNESS_DEFINITION_FRAGMENT_HANDLER_ID = (
    "ability.static.query-power-toughness-definition.v1"
)
COLORLESS_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID = (
    "ability.static.colorless-characteristic-definition.v1"
)
ALL_CREATURE_TYPES_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID = (
    "ability.static.all-creature-types-characteristic-definition.v1"
)


class ProwessAbilityFragmentHandler:
    handler_id: str = PROWESS_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.prowess"
    event: str = "spell.cast"
    rule_references: tuple[str, ...] = (
        "601.2i",
        "603.2",
        "603.3",
        "702.108",
        "702.108a",
        "702.108b",
    )
    capability_dependencies: tuple[str, ...] = ("trigger.keyword.prowess",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> SpellCastKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=SpellCastKeywordTriggerSpec,
        )
        if fragment.kind is not SpellCastKeywordTriggerKind.PROWESS:
            raise SemanticNodeError(
                "The Prowess runtime handler requires a Prowess fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class TriggerMultiplierAbilityFragmentHandler:
    handler_id: str = TRIGGER_MULTIPLIER_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.trigger_multiplier"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("603.2d",)
    capability_dependencies: tuple[str, ...] = (
        "trigger.multiplier.artifact_or_creature_enters",
        "trigger.multiplier.another_creature_of_chosen_type",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> TriggerMultiplierSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=TriggerMultiplierSpec,
        )
        if self.handler_id==TRIGGER_MULTIPLIER_FRAGMENT_HANDLER_ID and fragment.schema_version!=1:
            raise SemanticNodeError('Historical trigger multiplier handler requires schema one')
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class TypedTriggerParticipationAbilityFragmentHandler(TriggerMultiplierAbilityFragmentHandler):
    handler_id: str = 'ability.static.trigger-participation.v2'
    family: str = 'ability.static.trigger_participation'
    capability_dependencies: tuple[str,...] = ('trigger.participation.typed_source_event',)
    rule_references: tuple[str,...] = ('101.2','603.2','603.2d','603.10')

    def validate(self,descriptor):
        fragment=super(TypedTriggerParticipationAbilityFragmentHandler,self).validate(descriptor)
        if fragment.schema_version!=2:raise SemanticNodeError('Typed participation requires its schema-two fragment')
        if fragment.capability_id not in self.capability_dependencies:raise SemanticNodeError('Trigger participation outcome disagrees with its handler')
        return fragment


@dataclass(frozen=True, slots=True)
class WardAbilityFragmentHandler:
    handler_id: str = WARD_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.ward"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("603.3", "702.21", "702.21a")
    capability_dependencies: tuple[str, ...] = (
        "trigger.keyword.ward.fixed_generic",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> WardSpec:
        spec = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=WardSpec,
        )
        requires_life = WARD_MANA_AND_LIFE_CAPABILITY in self.capability_dependencies
        if error := spec.mana_payment_validation_error(requires_life=requires_life):
            raise SemanticNodeError(error)
        return spec

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class WardManaAndLifeAbilityFragmentHandler(WardAbilityFragmentHandler):
    handler_id: str = "ability.trigger.ward.fixed-mana-and-life.v1"
    rule_references: tuple[str, ...] = ("118.4", "118.5", "119.4", "603.3", "702.21a")
    capability_dependencies: tuple[str, ...] = ("trigger.keyword.ward.fixed_mana_and_life",)


@dataclass(frozen=True, slots=True)
class WardNonmanaAbilityFragmentHandler:
    handler_id: str = WARD_NONMANA_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.ward"
    event: str = "continuous"
    rule_references: tuple[str, ...] = (
        "118.4",
        "118.5",
        "119.4",
        "603.3",
        "702.21",
        "702.21a",
    )
    capability_dependencies: tuple[str, ...] = (
        "trigger.keyword.ward.fixed_nonmana",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> WardSpec:
        spec = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=WardSpec,
        )
        if spec.schema_version not in {2, 8, 9, 10, 11, 12, 13}:
            raise SemanticNodeError(
                "Fixed-nonmana Ward handler requires a represented nonmana Ward cost"
            )
        return spec

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class WardSacrificeAbilityFragmentHandler(WardNonmanaAbilityFragmentHandler):
    handler_id: str = WARD_SACRIFICE_FRAGMENT_HANDLER_ID
    rule_references: tuple[str, ...] = ("118.4", "118.5", "603.3", "701.21a", "702.21a")
    capability_dependencies: tuple[str, ...] = (
        "trigger.keyword.ward.fixed_sacrifice", "trigger.keyword.ward.two_permanents",
        "trigger.keyword.ward.three_nonland_permanents",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> WardSpec:
        spec = _fragment(
            descriptor, handler_id=self.handler_id, event=self.event, expected_type=WardSpec,
        )
        if spec.sacrifice_scope is None:
            raise SemanticNodeError("Fixed-sacrifice Ward requires its typed battlefield cost")
        return spec


@dataclass(frozen=True, slots=True)
class ToxicAbilityFragmentHandler:
    handler_id: str = TOXIC_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.toxic"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("120.3g", "702.164", "702.164a")
    capability_dependencies: tuple[str, ...] = ("damage.result.toxic",)

    def validate(self, descriptor: Mapping[str, Any]) -> ToxicSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=ToxicSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class LegendRuleExemptionAbilityFragmentHandler:
    handler_id: str = LEGEND_RULE_HANDLER
    schema_version: int = 1
    family: str = 'ability.static.legend_rule_exemption'
    event: str = 'continuous'
    rule_references: tuple[str, ...] = ('611.3a', '611.3b', '704.5j')
    capability_dependencies: tuple[str, ...] = (LEGEND_RULE_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> LegendRuleExemptionSpec:
        return _fragment(
            descriptor, handler_id=self.handler_id, event=self.event,
            expected_type=LegendRuleExemptionSpec,
        )

    def lower(self, descriptor, context) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class CounterMaximumAbilityFragmentHandler:
    handler_id: str = COUNTER_MAXIMUM_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.counter_maximum"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("704.3", "704.5r")
    capability_dependencies: tuple[str, ...] = (
        "state_based.counter_maximum.fixed_self",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> CounterMaximumSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CounterMaximumSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class ConditionalKeywordAbilityFragmentHandler:
    handler_id: str = CONDITIONAL_KEYWORD_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.conditional_keyword"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("604.1", "611.3a", "613.1f")
    capability_dependencies: tuple[str, ...] = (
        "continuous.characteristics.conditional_keyword",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> ConditionalKeywordSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=ConditionalKeywordSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class StaticComponentScopeAbilityFragmentHandler:
    """Carry one generic parent-to-child static component scope."""

    handler_id: str = STATIC_COMPONENT_SCOPE_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.component_scope"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = (
        "604.1",
        "613.1f",
        "711.2",
        "716.2a",
    )
    capability_dependencies: tuple[str, ...] = ()

    def validate(
        self,
        descriptor: Mapping[str, Any],
    ) -> StaticComponentScopeSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=StaticComponentScopeSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DynamicPowerToughnessAbilityFragmentHandler:
    handler_id: str = DYNAMIC_POWER_TOUGHNESS_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.dynamic_power_toughness"
    event: str = "continuous"
    rule_references: tuple[str, ...] = (
        "604.1",
        "611.3a",
        "613.1g",
        "613.4b",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.characteristics.dynamic_power_toughness",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> DynamicPowerToughnessSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=DynamicPowerToughnessSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class QueryCharacteristicModifierAbilityFragmentHandler:
    handler_id: str = QUERY_CHARACTERISTIC_MODIFIER_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.query_characteristic_modifier"
    event: str = "continuous"
    rule_references: tuple[str, ...] = (
        "604.1",
        "611.3a",
        "613.1f",
        "613.1g",
        "613.4b",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.characteristics.query_count_modifier",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> QueryCharacteristicModifierSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=QueryCharacteristicModifierSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class QueryPowerToughnessDefinitionAbilityFragmentHandler:
    handler_id: str = QUERY_POWER_TOUGHNESS_DEFINITION_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.query_power_toughness_definition"
    event: str = "continuous"
    rule_references: tuple[str, ...] = (
        "604.3",
        "611.3a",
        "613.1g",
        "613.4a",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.characteristics.query_power_toughness_definition",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> QueryPowerToughnessDefinitionSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=QueryPowerToughnessDefinitionSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler:
    handler_id: str = (
        ALL_CREATURE_TYPES_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID
    )
    schema_version: int = 1
    family: str = "ability.static.all_creature_types_characteristic_definition"
    event: str = "continuous"
    rule_references: tuple[str, ...] = (
        "205.3m",
        "604.3",
        "613.1d",
        "702.73",
        "702.73a",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.characteristics.changeling",
    )

    def validate(
        self,
        descriptor: Mapping[str, Any],
    ) -> AllCreatureTypesCharacteristicDefinitionSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=AllCreatureTypesCharacteristicDefinitionSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class ColorlessCharacteristicDefinitionAbilityFragmentHandler:
    handler_id: str = (
        COLORLESS_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID
    )
    schema_version: int = 1
    family: str = "ability.static.colorless_characteristic_definition"
    event: str = "continuous"
    rule_references: tuple[str, ...] = (
        "604.3",
        "613.1e",
        "702.114",
        "702.114a",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.characteristics.devoid",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> ColorlessCharacteristicDefinitionSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=ColorlessCharacteristicDefinitionSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)
