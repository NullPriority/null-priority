from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..ability_fragments import (
    AllCreatureTypesCharacteristicDefinitionSpec,
    ActivationProhibitionSpec,
    AbilityFragmentError,
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    ColorlessCharacteristicDefinitionSpec,
    ConditionalKeywordSpec,
    CounterMaximumSpec,
    DeclarationCostTemplate,
    DeclarationRequirementTemplate,
    DeclarationRestrictionTemplate,
    DamageKeywordTriggerKind,
    DamageKeywordTriggerSpec,
    DynamicPowerToughnessSpec,
    QueryCharacteristicModifierSpec,
    QueryPowerToughnessDefinitionSpec,
    ProtectionSpec,
    PARTNER_WITH_FRAGMENT_HANDLER_ID,
    PartnerWithSpec,
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    STATIC_COMPONENT_SCOPE_FRAGMENT_HANDLER_ID,
    StaticAbilityFragment,
    StaticComponentScopeSpec,
    ToxicSpec,
    ability_fragment_from_dict,
    decayed_ability_fragments,
)
from ..legend_rule_model import LEGEND_RULE_CAPABILITY, LEGEND_RULE_HANDLER, LegendRuleExemptionSpec
from ..enchant_spec import SimpleEnchantSpec, TypedEnchantSpec
from ..enchant_spec import LinkedGraveyardCreatureEnchantSpec
from ..declaration_fragments import DECLARATION_COMPONENT_CAPABILITY_ID
from ..defender_permission import DefenderAttackPermission, DEFENDER_PERMISSION_CAPABILITY, DEFENDER_PERMISSION_HANDLER
from ..block_capacity_model import BlockCapacitySpec, BLOCK_CAPACITY_CAPABILITY, BLOCK_CAPACITY_HANDLER
from ..as_unblocked import AsUnblockedAssignmentPermission, AS_UNBLOCKED_CAPABILITY, AS_UNBLOCKED_HANDLER
from ..toughness_assignment_model import ToughnessAssignmentSpec,TOUGHNESS_ASSIGNMENT_CAPABILITY,TOUGHNESS_ASSIGNMENT_HANDLER
from ..umbra_armor_model import UmbraArmorSpec, UMBRA_ARMOR_FRAGMENT_CAPABILITY, UMBRA_ARMOR_HANDLER
from ..ability_fragment_primitives import (
    CREW_POWER_BONUS_CAPABILITY, CREW_POWER_BONUS_HANDLER_ID,
    CREW_SADDLE_POWER_BONUS_CAPABILITY, CREW_SADDLE_POWER_BONUS_HANDLER_ID, CrewPowerBonusSpec,
)
from ..untap_restraint_model import AttachedUntapRestraintSpec,UNTAP_RESTRAINT_CAPABILITY,UNTAP_RESTRAINT_HANDLER
from ..enchanted_player_model import EnchantedPlayerAttackRequirementSpec,ENCHANTED_PLAYER_ATTACK_CAPABILITY,ENCHANTED_PLAYER_ATTACK_HANDLER
from ..bound_declaration_model import BoundStaticDeclarationRulesSpec,BOUND_DECLARATION_CAPABILITY,BOUND_DECLARATION_HANDLER
from ..rules.capabilities import load_default_capability_registry
from ..trigger_participation import TriggerMultiplierSpec, WardSpec, WARD_MANA_AND_LIFE_CAPABILITY
from ..trigger_participation_query_model import DUNGEON_ROOM_MULTIPLIER_COMPONENT
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError
from .venture_limit import VentureLimitHandler
from .target_restrictions import TargetRestrictionHandler
from .target_requirements import FlagbearerTargetRequirementHandler
from .graveyard_copy_keyword import GraveyardCopyKeywordHandler
from .prototype import PrototypeAbilityHandler
from .mutate import MutateAbilityHandler
from .fuse import FuseAbilityHandler
from .enlist import EnlistAbilityFragmentHandler
from .exert import ExertAttackFragmentHandler


ENCHANT_FRAGMENT_HANDLER_ID = "ability.static.enchant.v1"
TYPED_ENCHANT_FRAGMENT_HANDLER_ID = "ability.static.enchant.typed.v2"
LINKED_GRAVEYARD_ENCHANT_HANDLER_ID = (
    "ability.enchant.linked_graveyard_creature.v1"
)
PROTECTION_FRAGMENT_HANDLER_ID = "ability.static.protection.v1"
FLANKING_FRAGMENT_HANDLER_ID = "ability.trigger.flanking.v1"
BUSHIDO_FRAGMENT_HANDLER_ID = "ability.trigger.bushido.v1"
EXALTED_FRAGMENT_HANDLER_ID = "ability.trigger.exalted.v1"
BATTLE_CRY_FRAGMENT_HANDLER_ID = "ability.trigger.battle_cry.v1"
MELEE_FRAGMENT_HANDLER_ID = "ability.trigger.melee.v1"
MENTOR_FRAGMENT_HANDLER_ID = "ability.trigger.mentor.v1"
DETHRONE_FRAGMENT_HANDLER_ID = "ability.trigger.dethrone.v1"
TRAINING_FRAGMENT_HANDLER_ID = "ability.trigger.training.v1"
DECAYED_FRAGMENT_HANDLER_ID = "ability.trigger.decayed.v1"
RENOWN_FRAGMENT_HANDLER_ID = "ability.trigger.renown.v1"
CASCADE_FRAGMENT_HANDLER_ID = "ability.trigger.cascade.v1"
PROWESS_FRAGMENT_HANDLER_ID = "ability.trigger.prowess.v1"
from .storm_fragment import STORM_FRAGMENT_HANDLER_ID, StormAbilityFragmentHandler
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
DECLARATION_COST_FRAGMENT_HANDLER_ID = (
    "ability.static.declaration-cost.v1"
)
DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID = (
    "ability.static.declaration-requirement.v1"
)
DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID = (
    "ability.static.declaration-restriction.v1"
)
DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID = (
    "ability.static.declaration-restriction-component.v1"
)


def _fragment(
    descriptor: Mapping[str, Any],
    *,
    handler_id: str,
    event: str,
    expected_type: type[StaticAbilityFragment],
) -> StaticAbilityFragment:
    exact_fields(
        descriptor,
        {"handler_id", "schema_version", "event", "fragment"},
        field="static ability fragment handler",
    )
    if descriptor["handler_id"] != handler_id:
        raise SemanticNodeError("Static ability fragment handler ID mismatch")
    if (
        type(descriptor["schema_version"]) is not int
        or descriptor["schema_version"] != 1
    ):
        raise SemanticNodeError(
            f"Unsupported {handler_id} schema version"
        )
    if descriptor["event"] != event:
        raise SemanticNodeError(
            f"{handler_id} must use the {event} event"
        )
    if not isinstance(descriptor["fragment"], Mapping):
        raise SemanticNodeError(
            "Static ability fragment must be an object"
        )
    try:
        fragment = ability_fragment_from_dict(descriptor["fragment"])
    except AbilityFragmentError as exc:
        raise SemanticNodeError(str(exc)) from exc
    if not isinstance(fragment, expected_type):
        raise SemanticNodeError(
            f"{handler_id} carries the wrong typed fragment"
        )
    return fragment


@dataclass(frozen=True, slots=True)
class EnchantAbilityFragmentHandler:
    handler_id: str = ENCHANT_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.enchant"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("303.4", "702.5a")
    capability_dependencies: tuple[str, ...] = (
        "attachment.aura.simple_object",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> SimpleEnchantSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=SimpleEnchantSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class TypedEnchantAbilityFragmentHandler:
    handler_id: str = TYPED_ENCHANT_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.enchant.typed"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("303.4", "702.5a")
    capability_dependencies: tuple[str, ...] = (
        "attachment.aura.typed_restriction",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> TypedEnchantSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=TypedEnchantSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DefenderPermissionAbilityFragmentHandler:
    handler_id: str = DEFENDER_PERMISSION_HANDLER
    schema_version: int = 1
    family: str = 'ability.static.defender_permission'
    event: str = 'continuous'
    rule_references: tuple[str, ...] = ('609.4', '702.3b', '508.1c')
    capability_dependencies: tuple[str, ...] = (DEFENDER_PERMISSION_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> DefenderAttackPermission:
        return _fragment(descriptor, handler_id=self.handler_id, event=self.event,
            expected_type=DefenderAttackPermission)

    def lower(self, descriptor: Mapping[str, Any], context: object) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class BlockCapacityAbilityFragmentHandler:
    handler_id: str = BLOCK_CAPACITY_HANDLER
    schema_version: int = 1
    family: str = 'ability.static.block_capacity'
    event: str = 'characteristics.evaluate'
    rule_references: tuple[str,...] = ('509.1a','611.3a','613.1f')
    capability_dependencies: tuple[str,...] = (BLOCK_CAPACITY_CAPABILITY,)

    def validate(self, descriptor):
        return _fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=BlockCapacitySpec)

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class AsUnblockedAssignmentFragmentHandler:
    handler_id: str = AS_UNBLOCKED_HANDLER
    schema_version: int = 1
    family: str = 'ability.static.as_unblocked_assignment'
    event: str = 'characteristics.evaluate'
    rule_references: tuple[str,...] = ('609.4','510.1c')
    capability_dependencies: tuple[str,...] = (AS_UNBLOCKED_CAPABILITY,)

    def validate(self,descriptor):
        return _fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=AsUnblockedAssignmentPermission)

    def lower(self,descriptor,context):
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True,slots=True)
class ToughnessAssignmentFragmentHandler:
    handler_id: str = TOUGHNESS_ASSIGNMENT_HANDLER
    schema_version: int = 1
    family: str = 'ability.static.toughness_assignment'
    event: str = 'characteristics.evaluate'
    rule_references: tuple[str,...] = ('510.1a','510.1c','510.1d','613.1f')
    capability_dependencies: tuple[str,...] = (TOUGHNESS_ASSIGNMENT_CAPABILITY,)

    def validate(self,descriptor):
        return _fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=ToughnessAssignmentSpec)

    def lower(self,descriptor,context):
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class UmbraArmorFragmentHandler:
    handler_id: str = UMBRA_ARMOR_HANDLER
    schema_version: int = 1
    family: str = "ability.static.umbra_armor"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("702.89a", "613.1f")
    capability_dependencies: tuple[str, ...] = (UMBRA_ARMOR_FRAGMENT_CAPABILITY,)

    def validate(self, descriptor):
        return _fragment(descriptor, handler_id=self.handler_id, event=self.event, expected_type=UmbraArmorSpec)

    def lower(self, descriptor, context):
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class ProtectionAbilityFragmentHandler:
    handler_id: str = PROTECTION_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.protection"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.16", "702.16a")
    capability_dependencies: tuple[str, ...] = (
        "protection.typed.debt",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> ProtectionSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=ProtectionSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class PartnerWithAbilityFragmentHandler:
    handler_id: str = PARTNER_WITH_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.partner_with"
    event: str = "game.setup"
    rule_references: tuple[str, ...] = ("702.124j",)
    capability_dependencies: tuple[str, ...] = (
        "format.commander.pairing.partner_with",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> PartnerWithSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=PartnerWithSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DeclarationCostAbilityFragmentHandler:
    handler_id: str = DECLARATION_COST_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.declaration_cost"
    event: str = "combat.declaration"
    rule_references: tuple[str, ...] = ("508.1h", "509.1d")
    capability_dependencies: tuple[str, ...] = (
        DECLARATION_COMPONENT_CAPABILITY_ID,
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> DeclarationCostTemplate:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=DeclarationCostTemplate,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DeclarationRequirementAbilityFragmentHandler:
    handler_id: str = DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.declaration_requirement"
    event: str = "combat.declaration"
    rule_references: tuple[str, ...] = ("508.1d", "509.1c")
    capability_dependencies: tuple[str, ...] = (
        DECLARATION_COMPONENT_CAPABILITY_ID,
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> DeclarationRequirementTemplate:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=DeclarationRequirementTemplate,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DeclarationRestrictionAbilityFragmentHandler:
    handler_id: str = DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.declaration_restriction"
    event: str = "combat.declaration"
    rule_references: tuple[str, ...] = ("508.1c", "509.1b")
    capability_dependencies: tuple[str, ...] = (
        DECLARATION_COMPONENT_CAPABILITY_ID,
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> DeclarationRestrictionTemplate:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=DeclarationRestrictionTemplate,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


from ..crew import CREW_PROHIBITION_HANDLER, CREW_PROHIBITION_CAPABILITY, CrewProhibitionSpec


@dataclass(frozen=True, slots=True)
class CrewProhibitionHandler(DeclarationRequirementAbilityFragmentHandler):
    handler_id: str = CREW_PROHIBITION_HANDLER
    family: str = "ability.static.cant_crew_vehicles"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("101.2", "611.3b", "702.122d")
    capability_dependencies: tuple[str, ...] = (CREW_PROHIBITION_CAPABILITY,)

    def validate(self, descriptor):
        return _fragment(descriptor, handler_id=self.handler_id, event=self.event,
                         expected_type=CrewProhibitionSpec)


@dataclass(frozen=True,slots=True)
class CrewPowerBonusHandler(DeclarationRequirementAbilityFragmentHandler):
    handler_id: str = CREW_POWER_BONUS_HANDLER_ID
    family: str = "ability.static.crew_power_bonus"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("609.4", "611.3b", "702.122a", "702.122b")
    capability_dependencies: tuple[str, ...] = (CREW_POWER_BONUS_CAPABILITY,)
    saddle_mounts: bool = False

    def validate(self, descriptor):
        fragment = _fragment(descriptor, handler_id=self.handler_id, event=self.event,
            expected_type=CrewPowerBonusSpec)
        if fragment.saddle_mounts is not self.saddle_mounts:
            raise SemanticNodeError("Crew power bonus has the wrong payment scope")
        return fragment


@dataclass(frozen=True,slots=True)
class AttachedUntapRestraintHandler(DeclarationRequirementAbilityFragmentHandler):
    handler_id:str=UNTAP_RESTRAINT_HANDLER
    family:str='ability.static.attached_untap_restraint'
    event:str='characteristics.evaluate'
    rule_references:tuple[str,...]=('101.2','502.3','701.26b','611.3a','611.3b')
    capability_dependencies:tuple[str,...]=(UNTAP_RESTRAINT_CAPABILITY,)

    def validate(self,descriptor):
        return _fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=AttachedUntapRestraintSpec)


@dataclass(frozen=True, slots=True)
class EnchantedPlayerAttackRequirementHandler(DeclarationRequirementAbilityFragmentHandler):
    handler_id:str=ENCHANTED_PLAYER_ATTACK_HANDLER
    family:str='ability.static.enchanted_player_attack_requirement'
    event:str='characteristics.evaluate'
    rule_references:tuple[str,...]=('303.4c','303.4e','508.1d','611.3a','611.3b')
    capability_dependencies:tuple[str,...]=(ENCHANTED_PLAYER_ATTACK_CAPABILITY,)

    def validate(self,descriptor):
        return _fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=EnchantedPlayerAttackRequirementSpec)


@dataclass(frozen=True,slots=True)
class BoundStaticDeclarationRulesHandler(DeclarationRequirementAbilityFragmentHandler):
    handler_id:str=BOUND_DECLARATION_HANDLER
    family:str='ability.static.bound_declaration_rules'
    event:str='characteristics.evaluate'
    rule_references:tuple[str,...]=('611.1','611.3a','611.3b','508.1d','509.1b','509.1c')
    capability_dependencies:tuple[str,...]=(BOUND_DECLARATION_CAPABILITY,)

    def validate(self,descriptor):
        return _fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=BoundStaticDeclarationRulesSpec)


@dataclass(frozen=True,slots=True)
class AttachedActivationRuleHandler(DeclarationRequirementAbilityFragmentHandler):
    handler_id:str='ability.static.attached-activation-rule.v1'
    family:str='ability.static.attached_activation_rule'
    event:str='characteristics.evaluate'
    rule_references:tuple[str,...]=('611.3a','611.3b','602.1b')
    capability_dependencies:tuple[str,...]=('activation.restriction.attached_static_rule',)

    def validate(self,descriptor):
        spec=_fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=ActivationProhibitionSpec)
        if spec.schema_version!=2:raise SemanticNodeError('Attached activation rules require their independent source scope')
        return spec


@dataclass(frozen=True,slots=True)
class DeclarationRequirementComponentHandler(DeclarationRequirementAbilityFragmentHandler):
    handler_id: str = 'ability.static.declaration-requirement-component.v1'
    event: str = 'characteristics.evaluate'
    capability_dependencies: tuple[str, ...] = ('combat.requirement.bound_static_all_blockers',)

    def validate(self, descriptor: Mapping[str, Any]) -> DeclarationRequirementTemplate:
        fragment = super(DeclarationRequirementComponentHandler, self).validate(descriptor)
        if fragment.schema_version != 2:
            raise SemanticNodeError('Bound requirement components need a version-two fragment')
        return fragment


@dataclass(frozen=True, slots=True)
class DeclarationRestrictionComponentHandler:
    """Carry a source-anchored restriction beside a layer-6 component."""

    handler_id: str = DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.declaration_restriction_component"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("508.1c", "509.1b", "613.1f")
    capability_dependencies: tuple[str, ...] = (
        DECLARATION_COMPONENT_CAPABILITY_ID,
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> DeclarationRestrictionTemplate:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=DeclarationRestrictionTemplate,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class LinkedGraveyardEnchantFragmentHandler:
    handler_id: str = LINKED_GRAVEYARD_ENCHANT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.enchant.linked_graveyard_creature"
    event: str = "resolve"
    rule_references: tuple[str, ...] = (
        "303.4",
        "303.4a",
        "303.4f",
        "702.5a",
    )
    capability_dependencies: tuple[str, ...] = ()

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> LinkedGraveyardCreatureEnchantSpec:
        return _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=LinkedGraveyardCreatureEnchantSpec,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class FlankingAbilityFragmentHandler:
    handler_id: str = FLANKING_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.flanking"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.25", "702.25a", "702.25b")
    capability_dependencies: tuple[str, ...] = (
        "combat.trigger.flanking",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.FLANKING:
            raise SemanticNodeError(
                "The Flanking runtime handler requires a Flanking fragment"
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
class BushidoAbilityFragmentHandler:
    handler_id: str = BUSHIDO_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.bushido"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.45", "702.45a", "702.45b")
    capability_dependencies: tuple[str, ...] = (
        "combat.trigger.bushido",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind not in {
            CombatKeywordTriggerKind.BUSHIDO, CombatKeywordTriggerKind.BUSHIDO_ATTACKING_CREATURE_COUNT,
        }:
            raise SemanticNodeError(
                "The Bushido runtime handler requires a Bushido fragment"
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
class ExaltedAbilityFragmentHandler:
    handler_id: str = EXALTED_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.exalted"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.83", "702.83a", "702.83b")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.exalted",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.EXALTED:
            raise SemanticNodeError(
                "The Exalted runtime handler requires an Exalted fragment"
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
class BattleCryAbilityFragmentHandler:
    handler_id: str = BATTLE_CRY_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.battle_cry"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.91", "702.91a", "702.91b")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.battle_cry",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.BATTLE_CRY:
            raise SemanticNodeError(
                "The Battle Cry runtime handler requires a Battle Cry fragment"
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
class MeleeAbilityFragmentHandler:
    handler_id: str = MELEE_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.melee"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.121", "702.121a", "702.121b")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.melee",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.MELEE:
            raise SemanticNodeError(
                "The Melee runtime handler requires a Melee fragment"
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
class MentorAbilityFragmentHandler:
    handler_id: str = MENTOR_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.mentor"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.134", "702.134a", "702.134b")
    capability_dependencies: tuple[str, ...] = ("counter.producer.mentor",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.MENTOR:
            raise SemanticNodeError(
                "The Mentor runtime handler requires a Mentor fragment"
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
class DethroneAbilityFragmentHandler:
    handler_id: str = DETHRONE_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.dethrone"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.105", "702.105a", "702.105b")
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.dethrone",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.DETHRONE:
            raise SemanticNodeError(
                "The Dethrone runtime handler requires a Dethrone fragment"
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
class TrainingAbilityFragmentHandler:
    handler_id: str = TRAINING_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.training"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.149", "702.149a", "702.149b")
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.training",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.TRAINING:
            raise SemanticNodeError(
                "The Training runtime handler requires a Training fragment"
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
class DecayedAbilityFragmentHandler:
    handler_id: str = DECAYED_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.decayed"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.147a", "508.3a", "511.2")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.decayed",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.DECAYED:
            raise SemanticNodeError(
                "The Decayed runtime handler requires a Decayed fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        self.validate(descriptor)
        return decayed_ability_fragments()


@dataclass(frozen=True, slots=True)
class RenownAbilityFragmentHandler:
    handler_id: str = RENOWN_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.renown"
    event: str = "damage.dealt.self"
    rule_references: tuple[str, ...] = (
        "702.112",
        "702.112a",
        "702.112b",
        "702.112c",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.renown",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> DamageKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=DamageKeywordTriggerSpec,
        )
        if fragment.kind is not DamageKeywordTriggerKind.RENOWN:
            raise SemanticNodeError(
                "The Renown runtime handler requires a Renown fragment"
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
class CascadeAbilityFragmentHandler:
    handler_id: str = CASCADE_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.cascade"
    event: str = "spell.cast"
    rule_references: tuple[str, ...] = (
        "601.2i",
        "603.2",
        "603.3",
        "702.85",
        "702.85a",
        "702.85c",
    )
    capability_dependencies: tuple[str, ...] = ("trigger.keyword.cascade",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> SpellCastKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=SpellCastKeywordTriggerSpec,
        )
        if fragment.kind is not SpellCastKeywordTriggerKind.CASCADE:
            raise SemanticNodeError(
                "The Cascade runtime handler requires a Cascade fragment"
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


class AbilityFragmentRegistry(
    RuntimeComponentRegistry[object, StaticAbilityFragment]
):
    pass


@lru_cache(maxsize=1)
def default_ability_fragment_registry() -> AbilityFragmentRegistry:
    from .crew_abilities import crew_toughness_fragment_handlers
    from .player_ability_fragments import designation_handlers, player_protection_handlers
    from .ward_experience_fragment import ward_fragment_handlers

    from .all_colors import AllColorsDefinitionHandler, AllNonbasicLandTypesDefinitionHandler, FixedCreatureSubtypeDefinitionHandler
    from .off_battlefield_creatures import OffBattlefieldSelfCreatureHandler
    from .combat_metadata import AttachedGoadFragmentHandler
    from .deck_copy_limits import DeckCopyLimitFragmentHandler, DesignatedConstructionHandler
    from .rampage_fragment import RampageFragmentHandler
    from .block_as_though import source_owned_blocking_fragment_handlers
    from .commander_cast_copies import CommanderCastCopyHandler
    from .counter_permissions import CounterProhibitionAbilityFragmentHandler
    from .triggered_token_movement import TriggeredTokenMovementAbilityHandler
    from ..rules.activation.battlefield_grants import (
        BattlefieldCreatureActivationGrantHandler, GraveyardCreatureActivationGrantHandler,
        OpponentCreatureActivationGrantHandler,
    )
    registry = AbilityFragmentRegistry(
        (
            AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler(),
            BattleCryAbilityFragmentHandler(),
            BushidoAbilityFragmentHandler(),
            RampageFragmentHandler(),
            *source_owned_blocking_fragment_handlers(),
            CascadeAbilityFragmentHandler(),
            CounterMaximumAbilityFragmentHandler(),
            LegendRuleExemptionAbilityFragmentHandler(),
            CounterProhibitionAbilityFragmentHandler(),
            TriggeredTokenMovementAbilityHandler(),
            DeclarationCostAbilityFragmentHandler(),
            DefenderPermissionAbilityFragmentHandler(),
            BlockCapacityAbilityFragmentHandler(),
            PrototypeAbilityHandler(),
            MutateAbilityHandler(),
            FuseAbilityHandler(),
            EnlistAbilityFragmentHandler(),
            ExertAttackFragmentHandler(),
            AsUnblockedAssignmentFragmentHandler(),
            ToughnessAssignmentFragmentHandler(),
            AttachedGoadFragmentHandler(),
            DeckCopyLimitFragmentHandler(),
            DesignatedConstructionHandler(),
            UmbraArmorFragmentHandler(),
            DeclarationRequirementAbilityFragmentHandler(),
            AttachedUntapRestraintHandler(),
            CrewProhibitionHandler(),
            CrewPowerBonusHandler(),
            CrewPowerBonusHandler(
                handler_id=CREW_SADDLE_POWER_BONUS_HANDLER_ID, family="ability.static.crew_and_saddle_power_bonus",
                rule_references=("609.4", "611.3b", "702.122a", "702.122b", "702.171a", "702.171c"),
                capability_dependencies=(CREW_SADDLE_POWER_BONUS_CAPABILITY,), saddle_mounts=True,
            ),
            *crew_toughness_fragment_handlers(),
            EnchantedPlayerAttackRequirementHandler(),
            BoundStaticDeclarationRulesHandler(),
            AttachedActivationRuleHandler(),
            BattlefieldCreatureActivationGrantHandler(),
            GraveyardCreatureActivationGrantHandler(),
            OpponentCreatureActivationGrantHandler(),
            DeclarationRequirementComponentHandler(),
            DeclarationRestrictionAbilityFragmentHandler(),
            DeclarationRestrictionComponentHandler(),
            ConditionalKeywordAbilityFragmentHandler(),
            ColorlessCharacteristicDefinitionAbilityFragmentHandler(),
            AllColorsDefinitionHandler(),
            AllNonbasicLandTypesDefinitionHandler(), FixedCreatureSubtypeDefinitionHandler(),
            OffBattlefieldSelfCreatureHandler(),
            DethroneAbilityFragmentHandler(),
            DynamicPowerToughnessAbilityFragmentHandler(),
            QueryCharacteristicModifierAbilityFragmentHandler(),
            QueryPowerToughnessDefinitionAbilityFragmentHandler(),
            EnchantAbilityFragmentHandler(),
            TypedEnchantAbilityFragmentHandler(),
            ExaltedAbilityFragmentHandler(),
            FlankingAbilityFragmentHandler(),
            LinkedGraveyardEnchantFragmentHandler(),
            MeleeAbilityFragmentHandler(),
            MentorAbilityFragmentHandler(),
            ProtectionAbilityFragmentHandler(),
            *player_protection_handlers(),
            VentureLimitHandler(),
            TargetRestrictionHandler(),
            FlagbearerTargetRequirementHandler(),
            GraveyardCopyKeywordHandler(),
            *designation_handlers(),
            PartnerWithAbilityFragmentHandler(),
            ProwessAbilityFragmentHandler(),
            RenownAbilityFragmentHandler(),
            StormAbilityFragmentHandler(),
            CommanderCastCopyHandler(),
            StaticComponentScopeAbilityFragmentHandler(),
            TrainingAbilityFragmentHandler(),
            DecayedAbilityFragmentHandler(),
            TriggerMultiplierAbilityFragmentHandler(),
            TypedTriggerParticipationAbilityFragmentHandler(),
            TypedTriggerParticipationAbilityFragmentHandler(handler_id='ability.static.trigger-prohibition.v2',
                family='ability.static.trigger_prohibition',capability_dependencies=('trigger.participation.prohibition',)),
            TypedTriggerParticipationAbilityFragmentHandler(**DUNGEON_ROOM_MULTIPLIER_COMPONENT),
            ToxicAbilityFragmentHandler(),
            *ward_fragment_handlers(),
        )
    )
    return registry.freeze_with_capabilities(load_default_capability_registry())


def fragments_from_descriptors(
    descriptors: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
) -> tuple[StaticAbilityFragment, ...]:
    return default_ability_fragment_registry().lower_registered(descriptors, None)


__all__ = [
    "ALL_CREATURE_TYPES_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID",
    "ENCHANT_FRAGMENT_HANDLER_ID",
    "TYPED_ENCHANT_FRAGMENT_HANDLER_ID",
    "BUSHIDO_FRAGMENT_HANDLER_ID",
    "BATTLE_CRY_FRAGMENT_HANDLER_ID",
    "CASCADE_FRAGMENT_HANDLER_ID",
    "COUNTER_MAXIMUM_FRAGMENT_HANDLER_ID",
    "CONDITIONAL_KEYWORD_FRAGMENT_HANDLER_ID",
    "COLORLESS_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID",
    "DECLARATION_COST_FRAGMENT_HANDLER_ID",
    "DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID",
    "DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID",
    "DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID",
    "EXALTED_FRAGMENT_HANDLER_ID",
    "DYNAMIC_POWER_TOUGHNESS_FRAGMENT_HANDLER_ID",
    "QUERY_CHARACTERISTIC_MODIFIER_FRAGMENT_HANDLER_ID",
    "QUERY_POWER_TOUGHNESS_DEFINITION_FRAGMENT_HANDLER_ID",
    "FLANKING_FRAGMENT_HANDLER_ID",
    "LINKED_GRAVEYARD_ENCHANT_HANDLER_ID",
    "PROTECTION_FRAGMENT_HANDLER_ID",
    "MELEE_FRAGMENT_HANDLER_ID",
    "MENTOR_FRAGMENT_HANDLER_ID",
    "DETHRONE_FRAGMENT_HANDLER_ID",
    "TRAINING_FRAGMENT_HANDLER_ID",
    "DECAYED_FRAGMENT_HANDLER_ID",
    "RENOWN_FRAGMENT_HANDLER_ID",
    "PROWESS_FRAGMENT_HANDLER_ID",
    "STORM_FRAGMENT_HANDLER_ID",
    "STATIC_COMPONENT_SCOPE_FRAGMENT_HANDLER_ID",
    "TRIGGER_MULTIPLIER_FRAGMENT_HANDLER_ID",
    "WARD_FRAGMENT_HANDLER_ID",
    "WARD_NONMANA_FRAGMENT_HANDLER_ID",
    "WARD_SACRIFICE_FRAGMENT_HANDLER_ID",
    "TOXIC_FRAGMENT_HANDLER_ID",
    "EnchantAbilityFragmentHandler",
    "TypedEnchantAbilityFragmentHandler",
    "BushidoAbilityFragmentHandler",
    "BattleCryAbilityFragmentHandler",
    "CascadeAbilityFragmentHandler",
    "CounterMaximumAbilityFragmentHandler",
    "DeclarationCostAbilityFragmentHandler",
    "DeclarationRequirementAbilityFragmentHandler",
    "DeclarationRestrictionAbilityFragmentHandler",
    "DeclarationRestrictionComponentHandler",
    "ConditionalKeywordAbilityFragmentHandler",
    "AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler",
    "ColorlessCharacteristicDefinitionAbilityFragmentHandler",
    "ExaltedAbilityFragmentHandler",
    "FlankingAbilityFragmentHandler",
    "LinkedGraveyardEnchantFragmentHandler",
    "MeleeAbilityFragmentHandler",
    "MentorAbilityFragmentHandler",
    "DethroneAbilityFragmentHandler",
    "DynamicPowerToughnessAbilityFragmentHandler",
    "QueryCharacteristicModifierAbilityFragmentHandler",
    "QueryPowerToughnessDefinitionAbilityFragmentHandler",
    "TrainingAbilityFragmentHandler",
    "DecayedAbilityFragmentHandler",
    "RenownAbilityFragmentHandler",
    "ProwessAbilityFragmentHandler",
    "StormAbilityFragmentHandler",
    "StaticComponentScopeAbilityFragmentHandler",
    "TriggerMultiplierAbilityFragmentHandler",
    "ToxicAbilityFragmentHandler",
    "WardAbilityFragmentHandler",
    "WardNonmanaAbilityFragmentHandler",
    "WardSacrificeAbilityFragmentHandler",
    "ProtectionAbilityFragmentHandler",
    "PARTNER_WITH_FRAGMENT_HANDLER_ID",
    "PartnerWithAbilityFragmentHandler",
    "AbilityFragmentRegistry",
    "default_ability_fragment_registry",
    "fragments_from_descriptors",
]
