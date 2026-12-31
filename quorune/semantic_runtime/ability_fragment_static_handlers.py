from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..ability_fragments import (
    AbilityFragmentError,
    ActivationProhibitionSpec,
    DeclarationCostTemplate,
    DeclarationRequirementTemplate,
    DeclarationRestrictionTemplate,
    PARTNER_WITH_FRAGMENT_HANDLER_ID,
    PartnerWithSpec,
    ProtectionSpec,
    StaticAbilityFragment,
    ability_fragment_from_dict,
)
from ..enchant_spec import LinkedGraveyardCreatureEnchantSpec, SimpleEnchantSpec, TypedEnchantSpec
from ..declaration_fragments import DECLARATION_COMPONENT_CAPABILITY_ID
from ..defender_permission import DEFENDER_PERMISSION_CAPABILITY, DEFENDER_PERMISSION_HANDLER, DefenderAttackPermission
from ..block_capacity_model import BLOCK_CAPACITY_CAPABILITY, BLOCK_CAPACITY_HANDLER, BlockCapacitySpec
from ..as_unblocked import AS_UNBLOCKED_CAPABILITY, AS_UNBLOCKED_HANDLER, AsUnblockedAssignmentPermission
from ..toughness_assignment_model import TOUGHNESS_ASSIGNMENT_CAPABILITY, TOUGHNESS_ASSIGNMENT_HANDLER, ToughnessAssignmentSpec
from ..umbra_armor_model import UMBRA_ARMOR_FRAGMENT_CAPABILITY, UMBRA_ARMOR_HANDLER, UmbraArmorSpec
from ..ability_fragment_primitives import (
    CREW_POWER_BONUS_CAPABILITY,
    CREW_POWER_BONUS_HANDLER_ID,
    CREW_SADDLE_POWER_BONUS_CAPABILITY,
    CREW_SADDLE_POWER_BONUS_HANDLER_ID,
    CrewPowerBonusSpec,
)
from ..untap_restraint_model import AttachedUntapRestraintSpec, UNTAP_RESTRAINT_CAPABILITY, UNTAP_RESTRAINT_HANDLER
from ..enchanted_player_model import (
    ENCHANTED_PLAYER_ATTACK_CAPABILITY,
    ENCHANTED_PLAYER_ATTACK_HANDLER,
    EnchantedPlayerAttackRequirementSpec,
)
from ..bound_declaration_model import (
    BOUND_DECLARATION_CAPABILITY,
    BOUND_DECLARATION_HANDLER,
    BoundStaticDeclarationRulesSpec,
)
from .component_registry import exact_fields
from .context import SemanticNodeError

ENCHANT_FRAGMENT_HANDLER_ID = "ability.static.enchant.v1"
TYPED_ENCHANT_FRAGMENT_HANDLER_ID = "ability.static.enchant.typed.v2"
LINKED_GRAVEYARD_ENCHANT_HANDLER_ID = (
    "ability.enchant.linked_graveyard_creature.v1"
)
PROTECTION_FRAGMENT_HANDLER_ID = "ability.static.protection.v1"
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
