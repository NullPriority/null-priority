"""Canonical handler-family registration entries for the default semantic registry.

Imports are kept inside each family builder so importing this module or
``quorune.semantic_runtime`` does not eagerly load handler implementations or
introduce import cycles.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .handlers import SemanticNodeHandler


def p2_batch_entries_primary() -> tuple[SemanticNodeHandler, ...]:
    """Return the first slice of P2 batch, combat, and conditional runtime handlers."""
    from .bounce_exile_03_runtime import CybershipCybermanHandler, PrydwenKnightTokenHandler
    from .bounce_exile_04_runtime import P2_B2_09_HANDLERS
    from .bounce_exile_journey_psionic_runtime import P2_B3_41_HANDLERS
    from .combat_triggers_01_runtime import BrimazBlockTokenHandler
    from .combat_triggers_02_runtime import P2_B2_04_HANDLERS
    from .combat_triggers_09_runtime import P2_B2_19_HANDLERS
    from .combat_triggers_11_runtime import P2_B2_01_HANDLERS
    from .combat_triggers_13_runtime import SereneSleuthCombatHandler
    from .combat_triggers_14_runtime import (
        BreechesPirateImpulseHandler,
        FathomFleetCaptainTokenHandler,
    )
    from .conditional_activations import CONDITIONAL_ACTIVATION_HANDLERS
    from .defending_hand_sneak_attack import DEFENDING_HAND_SNEAK_ATTACK_HANDLERS
    from .draw_library_01_runtime import P2_B2_08_HANDLERS
    from .draw_library_02_runtime import P2_B1_19_HANDLERS
    from .draw_library_06_runtime import P2_B1_13_HANDLERS
    from .draw_library_reverse_river_runtime import P2_B2_16_HANDLERS
    from .mana_casting_02_runtime import P2_B1_25_HANDLERS
    from .mana_casting_05_runtime import P2_B2_24_HANDLERS
    from .mana_casting_06_runtime import P2_B2_15_HANDLERS
    from .mana_casting_07_runtime import P2_B2_20_HANDLERS
    from .mana_casting_obscuring_panoptic_runtime import P2_B2_06_HANDLERS
    from .modal_spells_01_runtime import CultOfSkaroAttackHandler, CyberConversionHandler
    from .static_control_01_runtime import P2_B1_16_HANDLERS
    from .static_control_05_runtime import P2_B2_02_HANDLERS
    from .tokens_counters_01_runtime import P2_B2_17_HANDLERS
    from .tokens_counters_03_runtime import P2_B1_18_HANDLERS
    from .tokens_counters_04_runtime import P2_B2_03_HANDLERS
    from .tokens_counters_07_runtime import P2_B2_23_HANDLERS
    from .tokens_counters_08_runtime import P2_B1_15_HANDLERS
    from .tokens_counters_09_runtime import P2_B1_17_HANDLERS
    from .tokens_counters_14_runtime import (
        MotherlodeReflexiveResolveHandler,
        ShaunLtbExileSynthsHandler,
    )

    return (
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
    )


def p2_batch_entries_extended() -> tuple[SemanticNodeHandler, ...]:
    """Return the remaining P2 batch runtime handlers in canonical order."""
    from .bounce_exile_01_runtime import P2_B2_14_HANDLERS
    from .bounce_exile_02_runtime import P2_B2_33_HANDLERS
    from .combat_triggers_03_runtime import P2_B2_27_HANDLERS
    from .combat_triggers_04_runtime import P2_B2_31_HANDLERS
    from .combat_triggers_05_runtime import P2_B2_35_HANDLERS
    from .combat_triggers_12_runtime import P2_B2_07_HANDLERS
    from .combat_triggers_17_runtime import P2_B3_11_HANDLERS
    from .combat_triggers_otherworldly_lunar_runtime import P2_B2_41_HANDLERS
    from .combat_triggers_wayta_sergeant_runtime import P2_B2_25_HANDLERS
    from .draw_library_03_runtime import P2_B2_21_HANDLERS
    from .draw_library_05_runtime import P2_B2_37_HANDLERS, P2_B3_14_HANDLERS
    from .draw_library_07_runtime import HistoricMaximumDrawHandler
    from .mana_casting_02_runtime import P2_B2_34_HANDLERS
    from .mana_casting_03_runtime import P2_B2_47_HANDLERS
    from .mana_casting_08_runtime import P2_B3_17_HANDLERS
    from .mana_casting_bygone_adipose_runtime import P2_B2_43_HANDLERS
    from .mana_casting_hatchery_repeated_runtime import P2_B3_10_HANDLERS
    from .modal_spells_death_displaced_runtime import P2_B2_12_HANDLERS
    from .static_control_02_runtime import P2_B2_51_HANDLERS
    from .static_control_06_runtime import P2_B2_26_HANDLERS
    from .static_control_07_runtime import P2_B2_36_HANDLERS
    from .static_control_09_runtime import P2_B2_22_HANDLERS
    from .tokens_counters_02_runtime import P2_B2_10_HANDLERS
    from .tokens_counters_05_runtime import P2_B2_29_HANDLERS
    from .tokens_counters_06_runtime import P2_B2_28_HANDLERS
    from .tokens_counters_11_runtime import P2_B3_36_HANDLERS
    from .tokens_counters_12_runtime import P2_B2_53_HANDLERS
    from .tokens_counters_girl_master_runtime import P2_B2_18_HANDLERS
    from .tokens_counters_gylwain_retether_runtime import P2_B3_07_HANDLERS
    from .tokens_counters_mirror_rashmi_runtime import P2_B3_22_HANDLERS
    from .tokens_counters_veronica_rose_runtime import P2_B2_49_HANDLERS

    return (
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
        HistoricMaximumDrawHandler(),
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
    )


def mechanic_runtime_entries() -> tuple[SemanticNodeHandler, ...]:
    """Return bespoke card-mechanic and earthbend runtime handlers."""
    from ..permanent_transform import FlipSourceHandler
    from .additional_beginning import ScheduledAdditionalBeginningHandler
    from .additional_end_step import ScheduleAdditionalEndStepHandler
    from .announced_unblockable_power import AnnouncedUnblockablePower2Handler
    from .combat_removal_handler import CombatRemovalHandler
    from .damage_and_controller_draw_x import DamageTargetAndControllerDrawXHandler
    from .distributed_token_creation import DistributedTokenCreationHandler
    from .earthbend_handlers import EARTHBEND_HANDLERS
    from .emblem_creation import CreateCompiledEmblemHandler
    from .exile_distributed_copy import DistributedExileCopiesHandler
    from .ghost_vacuum import (
        ExileGraveyardCardForGhostVacuumHandler,
        ReturnGhostVacuumCreaturesHandler,
    )
    from .goad_draw_mana import GoadDrawAddRedHandler
    from .graveyard_adventure import GrantGraveyardAdventureHandler
    from .graveyard_recycling import GraveyardRecyclingHandler
    from .library_bottom_results import LibraryBottomResultHandler
    from .mass_sacrifice_reanimate_prior import MassSacrificeReanimatePriorHandler
    from .multi_zone_artifact_copy import MultiZoneArtifactCopyHandler
    from .private_hand_collections import SelectedHandEntryHandler
    from .random_hand_look import LookRandomHandCardHandler, RevealRandomHandCardHandler
    from .revealed_library_top import (
        EnterRevealedLibraryTopHandler,
        RevealEachLibraryTopHandler,
    )
    from .roll_d4_treasure_pass_right import RollD4TreasuresPassRightHandler
    from .effect_handlers import turn_reversal_domain_handler
    from .scheduled_turn_skip import ScheduledTurnSkipHandler
    from .suspect_handler import HarnessHandler, SuspectHandler
    from .target_become_prepared import TargetBecomePreparedHandler
    from .target_controller_library_reveal import PlaceMatchingRevealedPermanentHandler
    from .token_mill_repeat import TokenMillRepeatHandler
    from .turn_graveyard_loss import ScheduleTurnGraveyardLossHandler

    return (
        GraveyardRecyclingHandler(),
        LookRandomHandCardHandler(),
        RevealRandomHandCardHandler(),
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
        turn_reversal_domain_handler(),
        ScheduledTurnSkipHandler(),
        FlipSourceHandler(),
        ScheduledAdditionalBeginningHandler(),
        ScheduleAdditionalEndStepHandler(),
        SuspectHandler(),
        HarnessHandler(),
        CombatRemovalHandler(),
        *EARTHBEND_HANDLERS,
    )


def core_semantic_handler_entries() -> tuple[SemanticNodeHandler, ...]:
    """Return generic, zone/counter/combat effect, and domain semantic handlers."""
    from .city_blessing import AscendSpellHandler
    from .combat_entry_activations import NINJUTSU_EFFECT_HANDLERS
    from .control_handlers import CONTROL_HANDLERS
    from .counter_bound_attack import CounterBoundAttackRestrictionHandler
    from .counter_placement_handlers import COUNTER_PLACEMENT_HANDLERS
    from .counter_removal_handlers import COUNTER_REMOVAL_HANDLERS
    from .destruction_handlers import DESTRUCTION_HANDLERS
    from .effect_handlers import DOMAIN_EFFECT_HANDLERS
    from .fixed_damage_set_handlers import FIXED_DAMAGE_SET_HANDLERS
    from .fixed_target_set_handlers import FIXED_TARGET_SET_HANDLERS
    from .game_hand_size import NoMaximumForGameHandler
    from .generic import GENERIC_HANDLERS
    from .impulse_access_handlers import IMPULSE_ACCESS_HANDLERS
    from .library_search_rules import ProhibitLibrarySearchHandler
    from .library_shuffle import FixedLibraryShuffleHandler
    from .next_turn_attack_restriction import NextTurnAttackRestrictionHandler
    from .permanent_exile_handlers import PERMANENT_EXILE_HANDLERS
    from .player_outcomes import PLAYER_OUTCOME_HANDLERS
    from .preparation import PrepareSourceHandler, UnprepareSourceHandler
    from .protected_attack_payments import ProtectedAttackPaymentHandler
    from .public_zone_move_handlers import PUBLIC_ZONE_MOVE_HANDLERS
    from .random_discard import RandomDiscardHandler
    from .random_graveyard_returns import (
        RANDOM_GRAVEYARD_EXILE_CAST_HANDLER,
        RandomGraveyardReturnHandler,
    )
    from .regeneration_handlers import REGENERATION_HANDLERS
    from .return_to_hand_handlers import RETURN_TO_HAND_HANDLERS
    from .scheduled_next_draw import ScheduledNextDrawResultHandler
    from .self_zone_move import SELF_ZONE_MOVE_EFFECT_HANDLERS
    from .stack_counter_handlers import STACK_COUNTER_HANDLERS
    from .station_handlers import STATION_HANDLERS
    from .tap_state_handlers import TAP_STATE_HANDLERS
    from .target_combat_damage_multiplier import TargetCombatDamageMultiplierHandler
    from .temporary_cast_restrictions import TemporaryCastRestrictionHandler
    from .temporary_draw_redirect import TemporaryDrawRedirectHandler
    from .unearth import UNEARTH_EFFECT_HANDLERS
    from .whole_hand_discard import WholeHandDiscardHandler
    from .zone_object_keyword_handlers import ZONE_OBJECT_KEYWORD_HANDLERS

    return (
        *GENERIC_HANDLERS,
        FixedLibraryShuffleHandler(),
        AscendSpellHandler(),
        WholeHandDiscardHandler(),
        RandomDiscardHandler(),
        RandomGraveyardReturnHandler(),
        RANDOM_GRAVEYARD_EXILE_CAST_HANDLER,
        TemporaryCastRestrictionHandler(),
        TemporaryDrawRedirectHandler(),
        ProtectedAttackPaymentHandler(),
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


__all__ = [
    "core_semantic_handler_entries",
    "mechanic_runtime_entries",
    "p2_batch_entries_extended",
    "p2_batch_entries_primary",
]
