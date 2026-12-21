from __future__ import annotations

from functools import lru_cache

from ..rules.capabilities import load_default_capability_registry
from .activated_abilities import (
    ACTIVATED_ABILITY_CATALOG_HANDLER_ID,
    ActivatedAbilityCatalogHandler,
    ActivatedAbilityCatalogRegistry,
    activated_abilities_from_descriptors,
    activated_ability_catalog_descriptor,
    default_activated_ability_catalog_registry,
    is_structural_activated_ability_catalog_program,
)
from .ability_fragments import (
    BATTLE_CRY_FRAGMENT_HANDLER_ID,
    BUSHIDO_FRAGMENT_HANDLER_ID,
    DECLARATION_COST_FRAGMENT_HANDLER_ID,
    DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID,
    DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID,
    ENCHANT_FRAGMENT_HANDLER_ID,
    TYPED_ENCHANT_FRAGMENT_HANDLER_ID,
    EXALTED_FRAGMENT_HANDLER_ID,
    FLANKING_FRAGMENT_HANDLER_ID,
    MELEE_FRAGMENT_HANDLER_ID,
    PROTECTION_FRAGMENT_HANDLER_ID,
    BattleCryAbilityFragmentHandler,
    BushidoAbilityFragmentHandler,
    DeclarationCostAbilityFragmentHandler,
    DeclarationRequirementAbilityFragmentHandler,
    DeclarationRestrictionAbilityFragmentHandler,
    ExaltedAbilityFragmentHandler,
    FlankingAbilityFragmentHandler,
    MeleeAbilityFragmentHandler,
    TypedEnchantAbilityFragmentHandler,
    default_ability_fragment_registry,
    fragments_from_descriptors,
)
from .context import (
    ReadOnlyHandlerContext,
    ReadOnlyRulesQuery,
    SemanticNodeError,
    SemanticSourceContext,
    semantic_source_context,
)
from .components import (
    describe_runtime_handler,
    runtime_component_inventory,
    runtime_component_registry_fingerprint,
    validate_runtime_handler_descriptors,
)
from .unearth import (
    default_ordinary_unearth_ability_registry,
    OrdinaryUnearthAbilityHandler,
    OrdinaryUnearthAbilityRegistry,
    ordinary_unearth_specs_from_descriptors,
    UNEARTH_EFFECT_HANDLERS,
    UnearthEffectHandler,
)
from .combat_entry_activations import (
    default_fixed_encore_ability_registry,
    default_fixed_ninjutsu_ability_registry,
    fixed_ninjutsu_specs_from_descriptors,
    fixed_encore_specs_from_descriptors,
    FixedNinjutsuAbilityHandler,
    FixedNinjutsuAbilityRegistry,
    FixedEncoreAbilityHandler,
    FixedEncoreAbilityRegistry,
    NINJUTSU_EFFECT_HANDLERS,
    NinjutsuEntryEffectHandler,
    EncoreTokensEffectHandler,
)
from .self_zone_move import SELF_ZONE_MOVE_EFFECT_HANDLERS
from .preparation import PrepareSourceHandler, UnprepareSourceHandler
from .cast_permissions import (
    CastPermissionRegistry,
    default_cast_permission_registry,
    FLASH_CAST_PERMISSION_HANDLER_ID,
    FlashCastPermissionHandler,
)
from .cast_costs import (
    AFFINITY_HANDLER_ID,
    AffinityCostHandler,
    AffinitySpec,
    CONVOKE_COST_EVENT,
    CONVOKE_HANDLER_ID,
    CastCostComponentRegistry,
    ConvokeCostHandler,
    affinity_handler_descriptor,
    default_cast_cost_component_registry,
)
from .continuous_components import (
    AddBasicLandTypeHandler,
    AddBasicLandTypeNode,
    ContinuousEffectComponentRegistry,
    ContinuousEffectSourceContext,
    FixedQueryAbilityGrantHandler,
    FixedQueryAbilityGrantNode,
    FixedPowerToughnessAnthemHandler,
    FixedPowerToughnessAnthemNode,
    FixedQueryPowerToughnessAnthemHandler,
    FixedQueryPowerToughnessAnthemNode,
    default_continuous_effect_component_registry,
)
from .attached_continuous import (
    ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID,
    AttachedFixedCharacteristicsHandler,
    AttachedFixedCharacteristicsNode,
)
from .counter_replacements import (
    collect_counter_placement_replacement_effects,
    CounterPlacementEventSpec,
    CounterPlacementReplacementRegistry,
    CounterPlacementReplacementResolution,
    CounterQuantityReplacementHandler,
    CounterQuantityReplacementNode,
    CounterQuantityReplacementV2Handler,
    CounterQuantityReplacementV2Node,
    CounterReplacementSourceContext,
    default_counter_placement_replacement_registry,
    resolve_counter_placement_replacements,
)
from .counter_placement_handlers import (
    COUNTER_PLACEMENT_HANDLERS,
    FixedCounterPlacementHandler,
    FixedCounterPlacementBatchHandler,
    FixedCounterPlacementSetHandler,
    FixedCounterPlacementTargetSetHandler,
    FixedPlayerCounterPlacementHandler,
)
from .control_handlers import CONTROL_HANDLERS, FixedControlHandler, FixedControlSetHandler
from .control_intents import GainControlIntent, GainControlSetIntent
from .counter_removal_handlers import (
    AllCounterRemovalHandler,
    COUNTER_REMOVAL_HANDLERS,
    FixedCounterRemovalHandler,
)
from .damage_replacements import (
    AllDamagePreventionHandler,
    AllDamagePreventionNode,
    AllDamagePreventionScopeNode,
    collect_damage_replacement_effects,
    DamageQuantityReplacementHandler,
    DamageQuantityReplacementNode,
    DamageQuantityReplacementV2Handler,
    DamageReplacementCondition,
    DamageReplacementRegistry,
    DamageReplacementSourceContext,
    default_damage_replacement_registry,
    FixedDamagePreventionHandler,
    FixedDamagePreventionNode,
    StaticDamageRedirectionHandler,
    StaticDamageRedirectionNode,
)
from .damage_results import (
    collect_damage_result_replacement_effects,
    DamageResultLifeFloorHandler,
    DamageResultLifeFloorNode,
    DamageResultReplacementRegistry,
    DamageResultReplacementSourceContext,
    default_damage_result_replacement_registry,
)
from .draw_replacements import (
    collect_draw_instruction_replacement_effects,
    collect_draw_replacement_effects,
    default_draw_replacement_registry,
    DREDGE_HANDLER_ID,
    DRAW_INSTRUCTION_MULTIPLIER_HANDLER_ID,
    DRAW_RESULT_MULTIPLIER_HANDLER_ID,
    DredgeReplacementHandler,
    DredgeReplacementNode,
    DrawInstructionMultiplierHandler,
    DrawInstructionMultiplierNode,
    DrawInstructionReplacementSourceContext,
    DrawResultMultiplierHandler,
    DrawResultMultiplierNode,
    DrawReplacementRegistry,
    DrawReplacementSourceContext,
)
from .draw_restrictions import (
    collect_draw_restrictions,
    current_draw_permission,
    default_draw_restriction_registry,
    DRAW_MAXIMUM_HANDLER_ID,
    DrawMaximumHandler,
    DrawMaximumNode,
    DrawRestrictionRegistry,
    DrawRestrictionSourceContext,
)
from .draw_reveals import (
    collect_draw_reveal_policies,
    default_draw_reveal_registry,
    DRAW_REVEAL_FIRST_HANDLER_ID,
    DrawRevealFirstHandler,
    DrawRevealFirstNode,
    DrawRevealPolicy,
    DrawRevealRegistry,
    DrawRevealSourceContext,
)
from .life_replacements import (
    collect_life_change_replacement_effects,
    default_life_replacement_registry,
    LifeGainMultiplierHandler,
    LifeGainMultiplierNode,
    LifeReplacementRegistry,
    LifeReplacementSourceContext,
)
from .untap_steps import (
    collect_untap_step_participations,
    current_untap_step_plan,
    default_untap_step_component_registry,
    StaticUntapStepParticipationHandler,
    UNTAP_STEP_HANDLER_ID,
    UntapStepComponentRegistry,
    UntapStepNode,
    UntapStepSourceContext,
)
from .executor import (
    DrawResolutionBatch,
    DrawResolutionRequest,
    SemanticIntentSink,
    draw_resolution_batch,
    execute_intent_plan,
    prepare_draw_resolution,
    prepare_stack_resolution_effect,
)
from .effect_handlers import DOMAIN_EFFECT_HANDLERS, DomainEffectHandler
from .destruction_handlers import (
    DESTRUCTION_HANDLERS,
    DestroyPermanentHandler,
    DestroyPermanentSetHandler,
)
from .regeneration_handlers import (
    CreateRegenerationShieldHandler,
    REGENERATION_HANDLERS,
)
from .permanent_exile_handlers import (
    ExilePermanentHandler,
    PERMANENT_EXILE_HANDLERS,
)
from .public_zone_move_handlers import (
    ExilePublicGraveyardCardHandler,
    MovePublicZoneSetHandler,
    PUBLIC_ZONE_MOVE_HANDLERS,
)
from .fixed_damage_set_handlers import (
    FIXED_DAMAGE_SET_HANDLERS,
    FixedDamageSetHandler,
)
from .fixed_target_set_handlers import (
    DestroyPermanentTargetSetHandler,
    FIXED_TARGET_SET_HANDLERS,
    MoveFixedTargetSetHandler,
    ReanimateFixedTargetSetHandler,
    SetFixedTargetSetTappedHandler,
)
from .impulse_access_handlers import (
    FixedImpulseAccessHandler,
    IMPULSE_ACCESS_HANDLERS,
)
from .return_to_hand_handlers import (
    RETURN_TO_HAND_HANDLERS,
    ReturnGraveyardCardToOwnerHandHandler,
    ReturnPermanentToOwnerHandHandler,
)
from .player_outcomes import PLAYER_OUTCOME_HANDLERS
from .stack_counter_handlers import (
    CounterStackTargetHandler,
    STACK_COUNTER_HANDLERS,
)
from .generic import GENERIC_HANDLERS
from .library_shuffle import FixedLibraryShuffleHandler
from .city_blessing import AscendSpellHandler
from .handlers import SemanticNodeHandler
from .intents import (
    AddManaIntent,
    AddSubtypeIntent,
    BecomeMonstrousIntent,
    BecomeRenownedIntent,
    BecomeMonarchIntent,
    CounterStackIntent,
    CopyControlledTokensIntent,
    CopyStackItemIntent,
    ChooseOneRestBottomRandomIntent,
    CreateTokenIntent,
    DealFixedDamageSetIntent,
    DrawCardsIntent,
    MillCardsIntent,
    ImpulseAccessIntent,
    InspectHandIntent,
    DomainEffectIntent,
    DestroyPermanentIntent,
    DestroyPermanentSetIntent,
    DestroyPermanentTargetsIntent,
    CreateRegenerationShieldIntent,
    IntentPlan,
    EliminatePlayersIntent,
    WinGameIntent,
    ExploreCompletedIntent,
    ConniveCompletedIntent,
    GrantZoneObjectKeywordIntent,
    ExilePermanentIntent,
    ExilePublicGraveyardCardIntent,
    LifeChangeIntent,
    LibrarySelectionIntent,
    MoveObjectsSimultaneouslyIntent,
    MadnessChoiceIntent,
    MiracleCastChoiceIntent,
    DiscoverCastIntent,
    DiscoverCleanupIntent,
    MovePublicZoneSetIntent,
    MoveLibraryCardsToBottomIntent,
    ScryLibraryIntent,
    SurveilLibraryIntent,
    PayManaCostIntent,
    PayLifeIntent,
    CounterPlacementAmount,
    PlaceCounterBatchIntent,
    PlaceCountersIntent,
    PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent,
    RemoveAllCountersIntent,
    RemoveCounterBatchIntent,
    RemoveCountersIntent,
    RecordChoiceIntent,
    RecordZoneMoveIntent,
    ReturnCardsToLibraryTopIntent,
    ReturnGraveyardCardToOwnerHandIntent,
    ReturnPermanentToOwnerHandIntent,
    ReorderLibraryTopIntent,
    RetargetStackItemIntent,
    RevealLibraryCardsIntent,
    SetCardDesignationIntent,
    SetPermanentTappedIntent,
    SetPermanentsTappedIntent,
    ShuffleLibraryIntent,
    UntapAllCreaturesIntent,
    ZoneMoveIntent,
    ProliferateIntent,
    ProliferateSubject,
)
from ..public_tap_state_sets import SetPublicPermanentsTappedIntent
from .interpreter import SemanticInterpreter
from .nodes import (
    BecomeMonarchNode,
    DrawEachPlayerNode,
    DrawNode,
    SetPermanentTappedNode,
    UntapAllCreaturesNode,
)
from .registry import (
    SemanticHandlerRegistry,
    SemanticHandlerRegistryError,
)
from .token_replacements import (
    AdditionalTokenIntent,
    AdditionalTokenReplacementHandler,
    AdditionalTokenReplacementNode,
    GenericAdditionalTokenReplacementHandler,
    TokenCreationReplacementRegistry,
    TokenCreationReplacementContext,
    TokenCreationReplacementResolution,
    TokenDefinition,
    default_token_creation_replacement_registry,
    resolve_token_creation_replacements,
)
from .tap_state_handlers import TAP_STATE_HANDLERS
from .whole_hand_discard import WholeHandDiscardHandler
from .random_discard import RandomDiscardHandler
from .random_graveyard_returns import RandomGraveyardReturnHandler, RANDOM_GRAVEYARD_EXILE_CAST_HANDLER
from .temporary_cast_restrictions import TemporaryCastRestrictionHandler
from .temporary_draw_redirect import TemporaryDrawRedirectHandler
from .target_combat_damage_multiplier import TargetCombatDamageMultiplierHandler
from .game_hand_size import NoMaximumForGameHandler
from .scheduled_next_draw import ScheduledNextDrawResultHandler
from .protected_attack_payments import ProtectedAttackPaymentHandler
from .next_turn_attack_restriction import NextTurnAttackRestrictionHandler
from .counter_bound_attack import CounterBoundAttackRestrictionHandler
from .library_search_rules import ProhibitLibrarySearchHandler
from .station_handlers import STATION_HANDLERS, StationCounterPlacementHandler
from .zone_object_keyword_handlers import (
    GrantZoneObjectKeywordHandler,
    ZONE_OBJECT_KEYWORD_HANDLERS,
)
from .zone_replacement_model import (
    PreparedZoneChange,
    ZoneChangeReplacementContext,
    ZoneChangeReplacementResolution,
    ZoneChangeReplacementSnapshot,
    ZoneChangeSubjectSnapshot,
    ZoneDestinationIntent,
    ZoneDestinationReplacementNode,
    ZoneReplacementError,
)
from .zone_replacements import (
    capture_zone_change_replacement_snapshot,
    collect_zone_change_replacement_effects,
    log_applied_zone_replacements,
    ZoneChangeReplacementRegistry,
    ZoneDestinationReplacementHandler,
    default_zone_change_replacement_registry,
    typed_entry_life_payment_amount,
    resolve_zone_change_replacements,
    prepare_zone_change_replacement,
    prepare_zone_change_replacement_batch,
    prepare_zone_change_replacement_snapshot,
)


@lru_cache(maxsize=1)
def default_semantic_handler_registry() -> SemanticHandlerRegistry:
    from .graveyard_recycling import GraveyardRecyclingHandler
    from .random_hand_look import LookRandomHandCardHandler
    from .announced_unblockable_power import AnnouncedUnblockablePower2Handler
    from .damage_and_controller_draw_x import DamageTargetAndControllerDrawXHandler
    from .turn_graveyard_loss import ScheduleTurnGraveyardLossHandler
    from .goad_draw_mana import GoadDrawAddRedHandler
    from .roll_d4_treasure_pass_right import RollD4TreasuresPassRightHandler
    from .target_become_prepared import TargetBecomePreparedHandler
    from .multi_zone_artifact_copy import MultiZoneArtifactCopyHandler
    from .ghost_vacuum import ExileGraveyardCardForGhostVacuumHandler, ReturnGhostVacuumCreaturesHandler
    from .mass_sacrifice_reanimate_prior import MassSacrificeReanimatePriorHandler
    from .graveyard_adventure import GrantGraveyardAdventureHandler
    from .private_hand_collections import SelectedHandEntryHandler
    from .distributed_token_creation import DistributedTokenCreationHandler
    from .exile_distributed_copy import DistributedExileCopiesHandler
    from .token_mill_repeat import TokenMillRepeatHandler
    from .library_bottom_results import LibraryBottomResultHandler
    from .earthbend_handlers import EARTHBEND_HANDLERS
    from .emblem_creation import CreateCompiledEmblemHandler
    from .revealed_library_top import EnterRevealedLibraryTopHandler, RevealEachLibraryTopHandler
    from .target_controller_library_reveal import PlaceMatchingRevealedPermanentHandler
    from ..permanent_transform import FlipSourceHandler
    from .scheduled_turn_skip import ScheduledTurnSkipHandler
    from .additional_beginning import ScheduledAdditionalBeginningHandler
    from .additional_end_step import ScheduleAdditionalEndStepHandler
    from .suspect_handler import HarnessHandler, SuspectHandler
    from .combat_removal_handler import CombatRemovalHandler
    from .combat_triggers_01_runtime import BrimazBlockTokenHandler
    from .combat_triggers_14_runtime import (
        BreechesPirateImpulseHandler,
        FathomFleetCaptainTokenHandler,
    )
    from .tokens_counters_03_runtime import P2_B1_18_HANDLERS
    from .tokens_counters_14_runtime import MotherlodeReflexiveResolveHandler, ShaunLtbExileSynthsHandler
    from .draw_library_06_runtime import P2_B1_13_HANDLERS
    from .tokens_counters_08_runtime import P2_B1_15_HANDLERS
    from .bounce_exile_03_runtime import CybershipCybermanHandler, PrydwenKnightTokenHandler
    from .mana_casting_02_runtime import P2_B1_25_HANDLERS
    from .tokens_counters_04_runtime import P2_B2_03_HANDLERS
    from .mana_casting_obscuring_panoptic_runtime import P2_B2_06_HANDLERS
    from .combat_triggers_02_runtime import P2_B2_04_HANDLERS
    from .modal_spells_01_runtime import CultOfSkaroAttackHandler, CyberConversionHandler
    from .mana_casting_06_runtime import P2_B2_15_HANDLERS
    from .combat_triggers_13_runtime import SereneSleuthCombatHandler
    from .combat_triggers_09_runtime import P2_B2_19_HANDLERS
    from .static_control_01_runtime import P2_B1_16_HANDLERS
    from .tokens_counters_09_runtime import P2_B1_17_HANDLERS
    from .static_control_05_runtime import P2_B2_02_HANDLERS
    from .draw_library_reverse_river_runtime import P2_B2_16_HANDLERS
    from .draw_library_02_runtime import P2_B1_19_HANDLERS
    from .combat_triggers_11_runtime import P2_B2_01_HANDLERS
    from .draw_library_01_runtime import P2_B2_08_HANDLERS
    from .bounce_exile_04_runtime import P2_B2_09_HANDLERS
    from .tokens_counters_01_runtime import P2_B2_17_HANDLERS
    from .mana_casting_07_runtime import P2_B2_20_HANDLERS
    from .tokens_counters_07_runtime import P2_B2_23_HANDLERS
    from .mana_casting_05_runtime import P2_B2_24_HANDLERS
    from .tokens_counters_02_runtime import P2_B2_10_HANDLERS
    from .modal_spells_death_displaced_runtime import P2_B2_12_HANDLERS
    from .combat_triggers_12_runtime import P2_B2_07_HANDLERS
    from .bounce_exile_01_runtime import P2_B2_14_HANDLERS
    from .tokens_counters_girl_master_runtime import P2_B2_18_HANDLERS
    from .combat_triggers_wayta_sergeant_runtime import P2_B2_25_HANDLERS
    from .combat_triggers_03_runtime import P2_B2_27_HANDLERS
    from .draw_library_03_runtime import P2_B2_21_HANDLERS
    from .tokens_counters_06_runtime import P2_B2_28_HANDLERS
    from .mana_casting_02_runtime import P2_B2_34_HANDLERS
    from .static_control_06_runtime import P2_B2_26_HANDLERS
    from .combat_triggers_04_runtime import P2_B2_31_HANDLERS
    from .combat_triggers_05_runtime import P2_B2_35_HANDLERS
    from .tokens_counters_05_runtime import P2_B2_29_HANDLERS
    from .draw_library_05_runtime import P2_B2_37_HANDLERS
    from .mana_casting_bygone_adipose_runtime import P2_B2_43_HANDLERS
    from .static_control_09_runtime import P2_B2_22_HANDLERS
    from .tokens_counters_veronica_rose_runtime import P2_B2_49_HANDLERS
    from .mana_casting_03_runtime import P2_B2_47_HANDLERS
    from .tokens_counters_gylwain_retether_runtime import P2_B3_07_HANDLERS
    from .static_control_07_runtime import P2_B2_36_HANDLERS
    from .combat_triggers_otherworldly_lunar_runtime import P2_B2_41_HANDLERS
    from .tokens_counters_12_runtime import P2_B2_53_HANDLERS
    from .static_control_02_runtime import P2_B2_51_HANDLERS
    from .bounce_exile_02_runtime import P2_B2_33_HANDLERS
    from .mana_casting_hatchery_repeated_runtime import P2_B3_10_HANDLERS
    from .bounce_exile_journey_psionic_runtime import P2_B3_41_HANDLERS
    from .draw_library_05_runtime import P2_B3_14_HANDLERS
    from .combat_triggers_17_runtime import P2_B3_11_HANDLERS
    from .mana_casting_08_runtime import P2_B3_17_HANDLERS
    from .tokens_counters_mirror_rashmi_runtime import P2_B3_22_HANDLERS
    from .tokens_counters_11_runtime import P2_B3_36_HANDLERS
    from .conditional_activations import CONDITIONAL_ACTIVATION_HANDLERS
    from .defending_hand_sneak_attack import DEFENDING_HAND_SNEAK_ATTACK_HANDLERS
    registry = SemanticHandlerRegistry(
        (
            *P2_B2_04_HANDLERS,
            *P2_B3_41_HANDLERS,
            BrimazBlockTokenHandler(),
            SereneSleuthCombatHandler(),
            *P2_B2_19_HANDLERS,
            *P2_B1_16_HANDLERS,
            *P2_B2_16_HANDLERS,
            FathomFleetCaptainTokenHandler(),
            BreechesPirateImpulseHandler(),
            *CONDITIONAL_ACTIVATION_HANDLERS,
            *DEFENDING_HAND_SNEAK_ATTACK_HANDLERS,
            *P2_B1_18_HANDLERS,
            ShaunLtbExileSynthsHandler(),
            MotherlodeReflexiveResolveHandler(),
            *P2_B1_13_HANDLERS,
            *P2_B1_15_HANDLERS,
            *P2_B1_25_HANDLERS,
            *P2_B2_06_HANDLERS,
            *P2_B1_17_HANDLERS,
            *P2_B2_01_HANDLERS,
            *P2_B2_20_HANDLERS,
            PrydwenKnightTokenHandler(),
            CybershipCybermanHandler(),
            *P2_B2_03_HANDLERS,
            CultOfSkaroAttackHandler(),
            CyberConversionHandler(),
            *P2_B2_15_HANDLERS,
            *P2_B2_02_HANDLERS,
            *P2_B1_19_HANDLERS,
            *P2_B2_08_HANDLERS,
            *P2_B2_09_HANDLERS,
            *P2_B2_17_HANDLERS,
            *P2_B2_23_HANDLERS,
            *P2_B2_24_HANDLERS,
            *P2_B2_10_HANDLERS,
            *P2_B2_12_HANDLERS,
            *P2_B2_07_HANDLERS,
            *P2_B2_14_HANDLERS,
            *P2_B2_18_HANDLERS,
            *P2_B2_25_HANDLERS,
            *P2_B2_27_HANDLERS,
            *P2_B2_21_HANDLERS,
            *P2_B2_28_HANDLERS,
            *P2_B2_34_HANDLERS,
            *P2_B2_26_HANDLERS,
            *P2_B2_31_HANDLERS,
            *P2_B2_35_HANDLERS,
            *P2_B2_29_HANDLERS,
            *P2_B2_37_HANDLERS,
            *P2_B2_43_HANDLERS,
            *P2_B2_22_HANDLERS,
            *P2_B2_49_HANDLERS,
            *P2_B2_47_HANDLERS,
            *P2_B3_07_HANDLERS,
            *P2_B2_36_HANDLERS,
            *P2_B2_41_HANDLERS,
            *P2_B2_53_HANDLERS,
            *P2_B2_51_HANDLERS,
            *P2_B2_33_HANDLERS,
            *P2_B3_10_HANDLERS,
            *P2_B3_14_HANDLERS,
            *P2_B3_11_HANDLERS,
            *P2_B3_17_HANDLERS,
            *P2_B3_22_HANDLERS,
            *P2_B3_36_HANDLERS,
            GraveyardRecyclingHandler(),
            LookRandomHandCardHandler(),
            AnnouncedUnblockablePower2Handler(),
            DamageTargetAndControllerDrawXHandler(),
            ScheduleTurnGraveyardLossHandler(),
            GoadDrawAddRedHandler(),
            RollD4TreasuresPassRightHandler(),
            TargetBecomePreparedHandler(),
            MultiZoneArtifactCopyHandler(),
            ExileGraveyardCardForGhostVacuumHandler(),
            ReturnGhostVacuumCreaturesHandler(),
            MassSacrificeReanimatePriorHandler(),
            GrantGraveyardAdventureHandler(),
            SelectedHandEntryHandler(),
            CreateCompiledEmblemHandler(),
            DistributedTokenCreationHandler(),
            DistributedExileCopiesHandler(),
            TokenMillRepeatHandler(),
            LibraryBottomResultHandler(),
            RevealEachLibraryTopHandler(),
            EnterRevealedLibraryTopHandler(),
            PlaceMatchingRevealedPermanentHandler(),
            ScheduledTurnSkipHandler(),
            FlipSourceHandler(),
            ScheduledAdditionalBeginningHandler(),
            ScheduleAdditionalEndStepHandler(),
            SuspectHandler(),
            HarnessHandler(),
            CombatRemovalHandler(),
            *EARTHBEND_HANDLERS,
            *GENERIC_HANDLERS,
            FixedLibraryShuffleHandler(),
            AscendSpellHandler(),
            WholeHandDiscardHandler(),
            RandomDiscardHandler(),
            RandomGraveyardReturnHandler(), RANDOM_GRAVEYARD_EXILE_CAST_HANDLER,
            TemporaryCastRestrictionHandler(), TemporaryDrawRedirectHandler(), ProtectedAttackPaymentHandler(),
            TargetCombatDamageMultiplierHandler(),
            NextTurnAttackRestrictionHandler(),
            CounterBoundAttackRestrictionHandler(),
            ScheduledNextDrawResultHandler(),
            NoMaximumForGameHandler(),
            ProhibitLibrarySearchHandler(),
            *TAP_STATE_HANDLERS,
            *DESTRUCTION_HANDLERS,
            *REGENERATION_HANDLERS,
            *PERMANENT_EXILE_HANDLERS,
            *PUBLIC_ZONE_MOVE_HANDLERS,
            *FIXED_DAMAGE_SET_HANDLERS,
            *FIXED_TARGET_SET_HANDLERS,
            *IMPULSE_ACCESS_HANDLERS,
            *RETURN_TO_HAND_HANDLERS,
            *STACK_COUNTER_HANDLERS,
            *PLAYER_OUTCOME_HANDLERS,
            *COUNTER_PLACEMENT_HANDLERS,
            *CONTROL_HANDLERS,
            *COUNTER_REMOVAL_HANDLERS,
            *STATION_HANDLERS,
            *ZONE_OBJECT_KEYWORD_HANDLERS,
            *UNEARTH_EFFECT_HANDLERS,
            *NINJUTSU_EFFECT_HANDLERS,
            *SELF_ZONE_MOVE_EFFECT_HANDLERS,
            PrepareSourceHandler(),
            UnprepareSourceHandler(),
            *DOMAIN_EFFECT_HANDLERS,
        )
    )
    _validate_handler_capabilities(registry)
    return registry.freeze()


def _validate_handler_capabilities(registry: SemanticHandlerRegistry) -> None:
    capabilities = load_default_capability_registry()
    missing = sorted(
        dependency
        for handler in registry.inventory()
        for dependency in handler["capability_dependencies"]
        if capabilities.capability(dependency) is None
    )
    if missing:
        raise SemanticHandlerRegistryError(
            "Semantic handlers reference unknown capabilities: "
            + ", ".join(missing)
        )


@lru_cache(maxsize=1)
def default_semantic_interpreter() -> SemanticInterpreter:
    return SemanticInterpreter(default_semantic_handler_registry())


__all__ = [
    "ACTIVATED_ABILITY_CATALOG_HANDLER_ID",
    "ActivatedAbilityCatalogHandler",
    "ActivatedAbilityCatalogRegistry",
    "activated_abilities_from_descriptors",
    "activated_ability_catalog_descriptor",
    "default_activated_ability_catalog_registry",
    "is_structural_activated_ability_catalog_program",
    "ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID",
    "AttachedFixedCharacteristicsHandler",
    "AttachedFixedCharacteristicsNode",
    "AddBasicLandTypeHandler",
    "AddBasicLandTypeNode",
    "AddManaIntent",
    "AddSubtypeIntent",
    "BecomeMonstrousIntent",
    "BecomeRenownedIntent",
    "BecomeMonarchIntent",
    "CounterStackIntent",
    "CounterStackTargetHandler",
    "CopyControlledTokensIntent",
    "CopyStackItemIntent",
    "ChooseOneRestBottomRandomIntent",
    "CreateTokenIntent",
    "DealFixedDamageSetIntent",
    "BecomeMonarchNode",
    "AdditionalTokenIntent",
    "AdditionalTokenReplacementHandler",
    "AdditionalTokenReplacementNode",
    "GenericAdditionalTokenReplacementHandler",
    "DrawCardsIntent",
    "MillCardsIntent",
    "ImpulseAccessIntent",
    "DomainEffectHandler",
    "DomainEffectIntent",
    "DestroyPermanentHandler",
    "DestroyPermanentIntent",
    "DestroyPermanentSetIntent",
    "DestroyPermanentTargetsIntent",
    "DestroyPermanentSetHandler",
    "DestroyPermanentTargetSetHandler",
    "CreateRegenerationShieldHandler",
    "CreateRegenerationShieldIntent",
    "ExilePermanentHandler",
    "ExilePermanentIntent",
    "FixedDamageSetHandler",
    "MoveFixedTargetSetHandler",
    "FixedImpulseAccessHandler",
    "ReturnPermanentToOwnerHandHandler",
    "ReturnGraveyardCardToOwnerHandHandler",
    "ReturnGraveyardCardToOwnerHandIntent",
    "ReturnPermanentToOwnerHandIntent",
    "DrawEachPlayerNode",
    "DrawNode",
    "DrawResolutionBatch",
    "DrawResolutionRequest",
    "ContinuousEffectComponentRegistry",
    "ContinuousEffectSourceContext",
    "CounterPlacementEventSpec",
    "AFFINITY_HANDLER_ID",
    "AffinityCostHandler",
    "AffinitySpec",
    "CONVOKE_COST_EVENT",
    "CONVOKE_HANDLER_ID",
    "CastCostComponentRegistry",
    "CastPermissionRegistry",
    "ConvokeCostHandler",
    "affinity_handler_descriptor",
    "CounterPlacementReplacementRegistry",
    "CounterPlacementReplacementResolution",
    "CounterQuantityReplacementHandler",
    "CounterQuantityReplacementNode",
    "CounterQuantityReplacementV2Handler",
    "CounterQuantityReplacementV2Node",
    "CounterReplacementSourceContext",
    "FixedCounterPlacementHandler",
    "FixedCounterPlacementBatchHandler",
    "FixedCounterPlacementSetHandler",
    "FixedCounterPlacementTargetSetHandler",
    "FixedPlayerCounterPlacementHandler",
    "FixedCounterRemovalHandler",
    "AllCounterRemovalHandler",
    "DamageQuantityReplacementHandler",
    "DamageQuantityReplacementNode",
    "DamageQuantityReplacementV2Handler",
    "DamageReplacementCondition",
    "DamageReplacementRegistry",
    "DamageReplacementSourceContext",
    "DamageResultLifeFloorHandler",
    "DamageResultLifeFloorNode",
    "DamageResultReplacementRegistry",
    "DamageResultReplacementSourceContext",
    "DREDGE_HANDLER_ID",
    "DRAW_INSTRUCTION_MULTIPLIER_HANDLER_ID",
    "DRAW_RESULT_MULTIPLIER_HANDLER_ID",
    "DRAW_MAXIMUM_HANDLER_ID",
    "DRAW_REVEAL_FIRST_HANDLER_ID",
    "DredgeReplacementHandler",
    "DredgeReplacementNode",
    "DrawInstructionMultiplierHandler",
    "DrawInstructionMultiplierNode",
    "DrawInstructionReplacementSourceContext",
    "DrawResultMultiplierHandler",
    "DrawResultMultiplierNode",
    "DrawMaximumHandler",
    "DrawMaximumNode",
    "DrawRevealFirstHandler",
    "DrawRevealFirstNode",
    "DrawRevealPolicy",
    "DrawRevealRegistry",
    "DrawRevealSourceContext",
    "DrawRestrictionRegistry",
    "DrawRestrictionSourceContext",
    "DrawReplacementRegistry",
    "DrawReplacementSourceContext",
    "collect_draw_reveal_policies",
    "default_draw_reveal_registry",
    "FixedQueryAbilityGrantHandler",
    "FixedQueryAbilityGrantNode",
    "FixedPowerToughnessAnthemHandler",
    "FixedPowerToughnessAnthemNode",
    "FixedQueryPowerToughnessAnthemHandler",
    "FixedQueryPowerToughnessAnthemNode",
    "FLASH_CAST_PERMISSION_HANDLER_ID",
    "FlashCastPermissionHandler",
    "FixedDamagePreventionHandler",
    "FixedDamagePreventionNode",
    "AllDamagePreventionHandler",
    "AllDamagePreventionNode",
    "AllDamagePreventionScopeNode",
    "StaticDamageRedirectionHandler",
    "StaticDamageRedirectionNode",
    "LifeGainMultiplierHandler",
    "LifeGainMultiplierNode",
    "LifeReplacementRegistry",
    "LifeReplacementSourceContext",
    "IntentPlan",
    "InspectHandIntent",
    "EliminatePlayersIntent",
    "ExploreCompletedIntent",
    "ConniveCompletedIntent",
    "GrantZoneObjectKeywordHandler",
    "GrantZoneObjectKeywordIntent",
    "LifeChangeIntent",
    "LibrarySelectionIntent",
    "MoveObjectsSimultaneouslyIntent",
    "MadnessChoiceIntent",
    "MiracleCastChoiceIntent",
    "DiscoverCastIntent",
    "DiscoverCleanupIntent",
    "MoveLibraryCardsToBottomIntent",
    "ScryLibraryIntent",
    "SurveilLibraryIntent",
    "PayManaCostIntent",
    "PayLifeIntent",
    "CounterPlacementAmount",
    "PlaceCounterBatchIntent",
    "PlaceCountersIntent",
    "PlaceCountersOnSetIntent",
    "PlaceCountersOnTargetsIntent",
    "PlacePlayerCountersIntent",
    "RemoveAllCountersIntent",
    "RemoveCounterBatchIntent",
    "RemoveCountersIntent",
    "ReadOnlyHandlerContext",
    "RecordChoiceIntent",
    "RecordZoneMoveIntent",
    "ReturnCardsToLibraryTopIntent",
    "ReorderLibraryTopIntent",
    "RetargetStackItemIntent",
    "RevealLibraryCardsIntent",
    "ReadOnlyRulesQuery",
    "SetCardDesignationIntent",
    "SetPermanentTappedIntent",
    "SetPermanentsTappedIntent",
    "SetPublicPermanentsTappedIntent",
    "SetFixedTargetSetTappedHandler",
    "ShuffleLibraryIntent",
    "SetPermanentTappedNode",
    "SemanticHandlerRegistry",
    "SemanticHandlerRegistryError",
    "SemanticIntentSink",
    "SemanticInterpreter",
    "SemanticNodeHandler",
    "SemanticNodeError",
    "SemanticSourceContext",
    "semantic_source_context",
    "TokenCreationReplacementContext",
    "TokenCreationReplacementRegistry",
    "TokenCreationReplacementResolution",
    "TokenDefinition",
    "UntapAllCreaturesIntent",
    "UNTAP_STEP_HANDLER_ID",
    "UntapStepComponentRegistry",
    "UntapStepNode",
    "UntapStepSourceContext",
    "StaticUntapStepParticipationHandler",
    "ZoneMoveIntent",
    "ProliferateIntent",
    "ProliferateSubject",
    "UntapAllCreaturesNode",
    "ZoneChangeReplacementContext",
    "ZoneChangeReplacementSnapshot",
    "ZoneChangeSubjectSnapshot",
    "ZoneChangeReplacementRegistry",
    "ZoneChangeReplacementResolution",
    "ZoneDestinationIntent",
    "ZoneDestinationReplacementHandler",
    "ZoneDestinationReplacementNode",
    "default_token_creation_replacement_registry",
    "default_continuous_effect_component_registry",
    "default_cast_cost_component_registry",
    "default_cast_permission_registry",
    "default_ability_fragment_registry",
    "default_counter_placement_replacement_registry",
    "default_damage_replacement_registry",
    "default_damage_result_replacement_registry",
    "default_draw_replacement_registry",
    "default_draw_restriction_registry",
    "default_life_replacement_registry",
    "default_untap_step_component_registry",
    "default_semantic_handler_registry",
    "default_semantic_interpreter",
    "default_zone_change_replacement_registry",
    "typed_entry_life_payment_amount",
    "draw_resolution_batch",
    "execute_intent_plan",
    "prepare_draw_resolution",
    "prepare_stack_resolution_effect",
    "resolve_token_creation_replacements",
    "resolve_counter_placement_replacements",
    "resolve_zone_change_replacements",
    "collect_zone_change_replacement_effects",
    "capture_zone_change_replacement_snapshot",
    "collect_counter_placement_replacement_effects",
    "collect_damage_replacement_effects",
    "collect_damage_result_replacement_effects",
    "collect_draw_replacement_effects",
    "collect_draw_instruction_replacement_effects",
    "collect_draw_restrictions",
    "current_draw_permission",
    "collect_life_change_replacement_effects",
    "collect_untap_step_participations",
    "current_untap_step_plan",
    "log_applied_zone_replacements",
    "prepare_zone_change_replacement",
    "prepare_zone_change_replacement_batch",
    "prepare_zone_change_replacement_snapshot",
    "PreparedZoneChange",
    "ZoneReplacementError",
    "describe_runtime_handler",
    "runtime_component_inventory",
    "runtime_component_registry_fingerprint",
    "validate_runtime_handler_descriptors",
    "ENCHANT_FRAGMENT_HANDLER_ID",
    "TYPED_ENCHANT_FRAGMENT_HANDLER_ID",
    "BATTLE_CRY_FRAGMENT_HANDLER_ID",
    "BUSHIDO_FRAGMENT_HANDLER_ID",
    "DECLARATION_COST_FRAGMENT_HANDLER_ID",
    "DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID",
    "DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID",
    "FLANKING_FRAGMENT_HANDLER_ID",
    "EXALTED_FRAGMENT_HANDLER_ID",
    "MELEE_FRAGMENT_HANDLER_ID",
    "PROTECTION_FRAGMENT_HANDLER_ID",
    "BattleCryAbilityFragmentHandler",
    "BushidoAbilityFragmentHandler",
    "DeclarationCostAbilityFragmentHandler",
    "DeclarationRequirementAbilityFragmentHandler",
    "DeclarationRestrictionAbilityFragmentHandler",
    "ExaltedAbilityFragmentHandler",
    "FlankingAbilityFragmentHandler",
    "MeleeAbilityFragmentHandler",
    "TypedEnchantAbilityFragmentHandler",
    "fragments_from_descriptors",
]
