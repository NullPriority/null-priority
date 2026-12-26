from __future__ import annotations

from functools import lru_cache
from typing import Any, Mapping

from ..ability_fragments import (
    PARTNER_WITH_FRAGMENT_HANDLER_ID,
    STATIC_COMPONENT_SCOPE_FRAGMENT_HANDLER_ID,
    StaticAbilityFragment,
)
from ..ability_fragment_primitives import (
    CREW_SADDLE_POWER_BONUS_CAPABILITY,
    CREW_SADDLE_POWER_BONUS_HANDLER_ID,
)
from ..rules.capabilities import load_default_capability_registry
from ..trigger_participation_query_model import DUNGEON_ROOM_MULTIPLIER_COMPONENT
from .ability_fragment_characteristic_handlers import (
    ALL_CREATURE_TYPES_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID,
    AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler,
    COLORLESS_CHARACTERISTIC_DEFINITION_FRAGMENT_HANDLER_ID,
    CONDITIONAL_KEYWORD_FRAGMENT_HANDLER_ID,
    COUNTER_MAXIMUM_FRAGMENT_HANDLER_ID,
    ColorlessCharacteristicDefinitionAbilityFragmentHandler,
    ConditionalKeywordAbilityFragmentHandler,
    CounterMaximumAbilityFragmentHandler,
    DYNAMIC_POWER_TOUGHNESS_FRAGMENT_HANDLER_ID,
    DynamicPowerToughnessAbilityFragmentHandler,
    LegendRuleExemptionAbilityFragmentHandler,
    PROWESS_FRAGMENT_HANDLER_ID,
    ProwessAbilityFragmentHandler,
    QUERY_CHARACTERISTIC_MODIFIER_FRAGMENT_HANDLER_ID,
    QUERY_POWER_TOUGHNESS_DEFINITION_FRAGMENT_HANDLER_ID,
    QueryCharacteristicModifierAbilityFragmentHandler,
    QueryPowerToughnessDefinitionAbilityFragmentHandler,
    StaticComponentScopeAbilityFragmentHandler,
    TOXIC_FRAGMENT_HANDLER_ID,
    TRIGGER_MULTIPLIER_FRAGMENT_HANDLER_ID,
    ToxicAbilityFragmentHandler,
    TriggerMultiplierAbilityFragmentHandler,
    TypedTriggerParticipationAbilityFragmentHandler,
    WARD_FRAGMENT_HANDLER_ID,
    WARD_NONMANA_FRAGMENT_HANDLER_ID,
    WARD_SACRIFICE_FRAGMENT_HANDLER_ID,
    WardAbilityFragmentHandler,
    WardManaAndLifeAbilityFragmentHandler,
    WardNonmanaAbilityFragmentHandler,
    WardSacrificeAbilityFragmentHandler,
)
from .ability_fragment_combat_handlers import (
    BATTLE_CRY_FRAGMENT_HANDLER_ID,
    BUSHIDO_FRAGMENT_HANDLER_ID,
    BattleCryAbilityFragmentHandler,
    BushidoAbilityFragmentHandler,
    CASCADE_FRAGMENT_HANDLER_ID,
    CascadeAbilityFragmentHandler,
    DECAYED_FRAGMENT_HANDLER_ID,
    DETHRONE_FRAGMENT_HANDLER_ID,
    DecayedAbilityFragmentHandler,
    DethroneAbilityFragmentHandler,
    EXALTED_FRAGMENT_HANDLER_ID,
    ExaltedAbilityFragmentHandler,
    FLANKING_FRAGMENT_HANDLER_ID,
    FlankingAbilityFragmentHandler,
    MELEE_FRAGMENT_HANDLER_ID,
    MENTOR_FRAGMENT_HANDLER_ID,
    MeleeAbilityFragmentHandler,
    MentorAbilityFragmentHandler,
    RENOWN_FRAGMENT_HANDLER_ID,
    RenownAbilityFragmentHandler,
    TRAINING_FRAGMENT_HANDLER_ID,
    TrainingAbilityFragmentHandler,
)
from .ability_fragment_static_handlers import (
    AsUnblockedAssignmentFragmentHandler,
    AttachedActivationRuleHandler,
    AttachedUntapRestraintHandler,
    BlockCapacityAbilityFragmentHandler,
    BoundStaticDeclarationRulesHandler,
    CrewPowerBonusHandler,
    CrewProhibitionHandler as _CrewProhibitionHandler,
    DECLARATION_COST_FRAGMENT_HANDLER_ID,
    DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID,
    DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID,
    DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID,
    DeclarationCostAbilityFragmentHandler,
    DeclarationRequirementAbilityFragmentHandler,
    DeclarationRequirementComponentHandler,
    DeclarationRestrictionAbilityFragmentHandler,
    DeclarationRestrictionComponentHandler,
    DefenderPermissionAbilityFragmentHandler,
    ENCHANT_FRAGMENT_HANDLER_ID,
    EnchantAbilityFragmentHandler,
    EnchantedPlayerAttackRequirementHandler,
    LINKED_GRAVEYARD_ENCHANT_HANDLER_ID,
    LinkedGraveyardEnchantFragmentHandler,
    PROTECTION_FRAGMENT_HANDLER_ID,
    PartnerWithAbilityFragmentHandler,
    ProtectionAbilityFragmentHandler,
    TYPED_ENCHANT_FRAGMENT_HANDLER_ID,
    ToughnessAssignmentFragmentHandler,
    TypedEnchantAbilityFragmentHandler,
    UmbraArmorFragmentHandler,
    _fragment,
)
from .component_registry import RuntimeComponentRegistry
from .context import SemanticNodeError
from .enlist import EnlistAbilityFragmentHandler
from .exert import ExertAttackFragmentHandler
from .fuse import FuseAbilityHandler
from .graveyard_copy_keyword import GraveyardCopyKeywordHandler
from .mutate import MutateAbilityHandler
from .prototype import PrototypeAbilityHandler
from .storm_fragment import STORM_FRAGMENT_HANDLER_ID, StormAbilityFragmentHandler
from .target_requirements import FlagbearerTargetRequirementHandler
from .target_restrictions import TargetRestrictionHandler
from .venture_limit import VentureLimitHandler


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
        ControllerGraveyardArtifactActivationGrantHandler,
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
            ControllerGraveyardArtifactActivationGrantHandler(),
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


CrewProhibitionHandler = _CrewProhibitionHandler


# Top-level assignments preserve static AST exports for capability resolution.
from .ability_fragment_characteristic_handlers import (
    AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler as _cap_export_AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler,
    ColorlessCharacteristicDefinitionAbilityFragmentHandler as _cap_export_ColorlessCharacteristicDefinitionAbilityFragmentHandler,
    ConditionalKeywordAbilityFragmentHandler as _cap_export_ConditionalKeywordAbilityFragmentHandler,
    CounterMaximumAbilityFragmentHandler as _cap_export_CounterMaximumAbilityFragmentHandler,
    DynamicPowerToughnessAbilityFragmentHandler as _cap_export_DynamicPowerToughnessAbilityFragmentHandler,
    LegendRuleExemptionAbilityFragmentHandler as _cap_export_LegendRuleExemptionAbilityFragmentHandler,
    ProwessAbilityFragmentHandler as _cap_export_ProwessAbilityFragmentHandler,
    QueryCharacteristicModifierAbilityFragmentHandler as _cap_export_QueryCharacteristicModifierAbilityFragmentHandler,
    QueryPowerToughnessDefinitionAbilityFragmentHandler as _cap_export_QueryPowerToughnessDefinitionAbilityFragmentHandler,
    StaticComponentScopeAbilityFragmentHandler as _cap_export_StaticComponentScopeAbilityFragmentHandler,
    TypedTriggerParticipationAbilityFragmentHandler as _cap_export_TypedTriggerParticipationAbilityFragmentHandler,
    WardAbilityFragmentHandler as _cap_export_WardAbilityFragmentHandler,
    WardManaAndLifeAbilityFragmentHandler as _cap_export_WardManaAndLifeAbilityFragmentHandler,
    WardSacrificeAbilityFragmentHandler as _cap_export_WardSacrificeAbilityFragmentHandler,
)
from .ability_fragment_combat_handlers import (
    BattleCryAbilityFragmentHandler as _cap_export_BattleCryAbilityFragmentHandler,
    BushidoAbilityFragmentHandler as _cap_export_BushidoAbilityFragmentHandler,
    CascadeAbilityFragmentHandler as _cap_export_CascadeAbilityFragmentHandler,
    DecayedAbilityFragmentHandler as _cap_export_DecayedAbilityFragmentHandler,
    DethroneAbilityFragmentHandler as _cap_export_DethroneAbilityFragmentHandler,
    ExaltedAbilityFragmentHandler as _cap_export_ExaltedAbilityFragmentHandler,
    FlankingAbilityFragmentHandler as _cap_export_FlankingAbilityFragmentHandler,
    MeleeAbilityFragmentHandler as _cap_export_MeleeAbilityFragmentHandler,
    MentorAbilityFragmentHandler as _cap_export_MentorAbilityFragmentHandler,
    RenownAbilityFragmentHandler as _cap_export_RenownAbilityFragmentHandler,
    TrainingAbilityFragmentHandler as _cap_export_TrainingAbilityFragmentHandler,
)
from .ability_fragment_static_handlers import (
    AsUnblockedAssignmentFragmentHandler as _cap_export_AsUnblockedAssignmentFragmentHandler,
    AttachedActivationRuleHandler as _cap_export_AttachedActivationRuleHandler,
    AttachedUntapRestraintHandler as _cap_export_AttachedUntapRestraintHandler,
    BlockCapacityAbilityFragmentHandler as _cap_export_BlockCapacityAbilityFragmentHandler,
    BoundStaticDeclarationRulesHandler as _cap_export_BoundStaticDeclarationRulesHandler,
    CrewPowerBonusHandler as _cap_export_CrewPowerBonusHandler,
    DeclarationCostAbilityFragmentHandler as _cap_export_DeclarationCostAbilityFragmentHandler,
    DeclarationRequirementAbilityFragmentHandler as _cap_export_DeclarationRequirementAbilityFragmentHandler,
    DeclarationRequirementComponentHandler as _cap_export_DeclarationRequirementComponentHandler,
    DeclarationRestrictionAbilityFragmentHandler as _cap_export_DeclarationRestrictionAbilityFragmentHandler,
    DefenderPermissionAbilityFragmentHandler as _cap_export_DefenderPermissionAbilityFragmentHandler,
    EnchantedPlayerAttackRequirementHandler as _cap_export_EnchantedPlayerAttackRequirementHandler,
    LinkedGraveyardEnchantFragmentHandler as _cap_export_LinkedGraveyardEnchantFragmentHandler,
    ProtectionAbilityFragmentHandler as _cap_export_ProtectionAbilityFragmentHandler,
    ToughnessAssignmentFragmentHandler as _cap_export_ToughnessAssignmentFragmentHandler,
    UmbraArmorFragmentHandler as _cap_export_UmbraArmorFragmentHandler,
)
AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler = _cap_export_AllCreatureTypesCharacteristicDefinitionAbilityFragmentHandler
AsUnblockedAssignmentFragmentHandler = _cap_export_AsUnblockedAssignmentFragmentHandler
AttachedActivationRuleHandler = _cap_export_AttachedActivationRuleHandler
AttachedUntapRestraintHandler = _cap_export_AttachedUntapRestraintHandler
BattleCryAbilityFragmentHandler = _cap_export_BattleCryAbilityFragmentHandler
BlockCapacityAbilityFragmentHandler = _cap_export_BlockCapacityAbilityFragmentHandler
BoundStaticDeclarationRulesHandler = _cap_export_BoundStaticDeclarationRulesHandler
BushidoAbilityFragmentHandler = _cap_export_BushidoAbilityFragmentHandler
CascadeAbilityFragmentHandler = _cap_export_CascadeAbilityFragmentHandler
ColorlessCharacteristicDefinitionAbilityFragmentHandler = _cap_export_ColorlessCharacteristicDefinitionAbilityFragmentHandler
ConditionalKeywordAbilityFragmentHandler = _cap_export_ConditionalKeywordAbilityFragmentHandler
CounterMaximumAbilityFragmentHandler = _cap_export_CounterMaximumAbilityFragmentHandler
CrewPowerBonusHandler = _cap_export_CrewPowerBonusHandler
DecayedAbilityFragmentHandler = _cap_export_DecayedAbilityFragmentHandler
DeclarationCostAbilityFragmentHandler = _cap_export_DeclarationCostAbilityFragmentHandler
DeclarationRequirementAbilityFragmentHandler = _cap_export_DeclarationRequirementAbilityFragmentHandler
DeclarationRequirementComponentHandler = _cap_export_DeclarationRequirementComponentHandler
DeclarationRestrictionAbilityFragmentHandler = _cap_export_DeclarationRestrictionAbilityFragmentHandler
DefenderPermissionAbilityFragmentHandler = _cap_export_DefenderPermissionAbilityFragmentHandler
DethroneAbilityFragmentHandler = _cap_export_DethroneAbilityFragmentHandler
DynamicPowerToughnessAbilityFragmentHandler = _cap_export_DynamicPowerToughnessAbilityFragmentHandler
EnchantedPlayerAttackRequirementHandler = _cap_export_EnchantedPlayerAttackRequirementHandler
ExaltedAbilityFragmentHandler = _cap_export_ExaltedAbilityFragmentHandler
FlankingAbilityFragmentHandler = _cap_export_FlankingAbilityFragmentHandler
LegendRuleExemptionAbilityFragmentHandler = _cap_export_LegendRuleExemptionAbilityFragmentHandler
LinkedGraveyardEnchantFragmentHandler = _cap_export_LinkedGraveyardEnchantFragmentHandler
MeleeAbilityFragmentHandler = _cap_export_MeleeAbilityFragmentHandler
MentorAbilityFragmentHandler = _cap_export_MentorAbilityFragmentHandler
ProtectionAbilityFragmentHandler = _cap_export_ProtectionAbilityFragmentHandler
ProwessAbilityFragmentHandler = _cap_export_ProwessAbilityFragmentHandler
QueryCharacteristicModifierAbilityFragmentHandler = _cap_export_QueryCharacteristicModifierAbilityFragmentHandler
QueryPowerToughnessDefinitionAbilityFragmentHandler = _cap_export_QueryPowerToughnessDefinitionAbilityFragmentHandler
RenownAbilityFragmentHandler = _cap_export_RenownAbilityFragmentHandler
StaticComponentScopeAbilityFragmentHandler = _cap_export_StaticComponentScopeAbilityFragmentHandler
ToughnessAssignmentFragmentHandler = _cap_export_ToughnessAssignmentFragmentHandler
TrainingAbilityFragmentHandler = _cap_export_TrainingAbilityFragmentHandler
TypedTriggerParticipationAbilityFragmentHandler = _cap_export_TypedTriggerParticipationAbilityFragmentHandler
UmbraArmorFragmentHandler = _cap_export_UmbraArmorFragmentHandler
WardAbilityFragmentHandler = _cap_export_WardAbilityFragmentHandler
WardManaAndLifeAbilityFragmentHandler = _cap_export_WardManaAndLifeAbilityFragmentHandler
WardSacrificeAbilityFragmentHandler = _cap_export_WardSacrificeAbilityFragmentHandler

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
