from __future__ import annotations

from functools import lru_cache

from ..discover_model import (NONLAND_SCAN_CAPABILITY, NONLAND_SCAN_OPERATION,
                              NONLAND_SCAN_STEP_OPERATION, NONLAND_SCAN_CAST_OPERATION)
from .artifact_search_exchange import ArtifactSearchExchangeChoiceHandler
from .library_creature_arrival import LibraryCreatureArrivalChoiceHandler, LibraryLandArrivalReturnHandler
from .registry import SemanticChoiceRegistry
from .model import SemanticChoiceError
from ..rules.bargain_search import BARGAIN_SEARCH_CAPABILITIES, BARGAIN_SEARCH_CAST_OPERATION
from .composition_order import CompositionOrderHandler
from .control_recipient import ControlRecipientChoiceHandler
from .target_land_type import TargetLandTypeChoiceHandler
from .chosen_counter_removal import ChosenCounterRemovalHandler
from .chosen_counter_placement import ChosenCounterPlacementHandler
from .controlled_attachment_batch import ControlledAttachmentSetChoiceHandler
from .vehicle_dwarf_equipment import DwarfEquipmentChoiceHandler
from .paid_vehicle_equipment_search import PaidVehicleEquipmentSearchHandler
from .creature_stat_counter_set import OtherCreatureStatCounterSetHandler
from .captured_draw_keyword_grant import CapturedCounterKeywordGrantHandler, CapturedDrawKeywordGrantHandler
from .mutate import MutateMergeChoiceHandler
from .created_token_counters import CREATED_TOKEN_ATTACHMENT_HANDLERS, CREATED_TOKEN_COUNTER_HANDLERS
from .created_entry_aura_attachment import CREATED_ENTRY_AURA_ATTACHMENT_HANDLERS
from .equipment_unattach_protection import EquipmentUnattachProtectionHandler
from .end_step_sacrifice_reveal_lesser import EndStepSacrificeRevealLesserHandler
from .industrial_advancement import (
    IndustrialAdvancementSacrificeHandler,
    IndustrialAdvancementSelectHandler,
)
from .boonweaver_giant import BoonweaverGiantSearchHandler
from .sycorax_commander import SycoraxVillainousChoiceHandler
from .cait_sith_fortune_teller import CaitSithLuckySlotsPumpHandler
from .mysterious_stranger import (
    MysteriousStrangerCopyOfferHandler,
    MysteriousStrangerExileHandler,
)
from .incubate import INCUBATE_HANDLERS
from .investigate import SequentialInvestigateHandler
from .endure import SourceEndureChoiceHandler
from .departure_x_payment import DepartingXPaymentHandler
from .name_sticker import NameStickerChoiceHandler
from .budgeted_resolving_cast import BudgetedHandGraveyardCastHandler
from .blight import FixedBlightChoiceHandler
from .discover import DiscoverScanHandler, QUALIFIED_SCAN_HANDLERS
from .stack_counter_name_scan import STACK_COUNTER_NAME_SCAN_HANDLERS
from .discover_cast import DiscoverCastChoiceHandler
from .fixed_top_exile import FIXED_TOP_EXILE_HANDLERS
from .opponent_total_free_cast import OpponentTotalExileOnlyHandler, OpponentTotalFreeCastHandler
from .hideaway_play import HideawayPlayChoiceHandler
from .exile_until_same_name import REPEATED_LIBRARY_EXILE_HANDLERS
from .variable_library_selection import VariableLibrarySelectionHandler
from .public_library_piles import PublicLibraryPilesHandler
from .reveal_until_library_selection import RevealUntilLibrarySelectionHandler
from .opponent_land_prefix import OpponentLandPrefixChoiceHandler
from .one_revealed_card_placement import ONE_REVEALED_CARD_PLACEMENT_HANDLERS
from .revealed_creature_statistics import RevealedCreatureStatisticsHandler
from .extort import ExtortChoiceHandler
from .cast_x_nonland import CastXNonlandHandler
from .cast_x_reveal_creatures import CastXCreatureRevealHandler
from .damage_discard_sacrifice import DamageDiscardSacrificeHandler
from .spreading_plague import SpreadingPlagueChoiceHandler
from .great_unclean_one import GreatUncleanOneChoiceHandler
from .indulgent_tormentor import IndulgentTormentorChoiceHandler
from .slaughter_the_strong import SlaughterTheStrongChoiceHandler
from .hostile_negotiations import HostileNegotiationsChoiceHandler
from .murmurs_from_beyond import MurmursFromBeyondChoiceHandler
from .plunge_into_darkness import PlungePayLifeChoiceHandler, PlungeSacrificeChoiceHandler
from .balor import BalorArtifactSacrificeChoiceHandler
from .descendants_fury import DescendantsFurySacrificeChoiceHandler
from .lazav_dimir_mastermind import LazavCopyChoiceHandler
from .thousand_moons_smithy import ThousandMoonsSmithyTransformChoiceHandler
from .ashling_the_limitless import AshlingEndStepPaymentChoiceHandler
from .unbound_flourishing import UnboundFlourishingRetargetChoiceHandler
from .player_draw_mana_tax import PlayerDrawManaTaxChoiceHandler
from .etb_mana_spent_return import EtbManaSpentReturnChoiceHandler
from .mishra_claimed_by_gix import MishraMeldChoiceHandler
from .redoubled_stormsinger import RedoubledStormsingerChoiceHandler
from .loot_spell_discard_life import LootSpellDiscardLifeChoice
from .optional_hand_plot import OptionalHandPlotChoice
from .saga_treasure_sacrifice import SagaTreasureSacrificeChoice
from .sacrificed_source_inheritance import HANDLERS as SACRIFICED_SOURCE_INHERITANCE_HANDLERS
from .shrine_reveal_entry import ShrineRevealEntryChoice
from .dack_fayden_helping_hand import DackFaydenHelpingHandChoice
from .aurora_awakener_vivid import AuroraAwakenerVividChoice
from .mixed_target_ordered_results import MixedTargetOrderedResultsChoice
from .player_graveyard_selected_shuffle import PlayerGraveyardSelectedShuffleChoice
from .mana_contribution_draw import ManaContributionDrawHandler
from .secret_number import SecretNumberExtremesHandler
from .announced_permanent_reveal import AnnouncedPermanentRevealHandler
from .target_permanent_shuffle_reveal import TargetPermanentShuffleRevealHandler
from .opponent_library_shuffle import OpponentShuffleTopPartitionHandler
from .fame_fortune import FameFortuneChoiceHandler
from .planar_vote import PlanarVoteHandler, RedDiscardHandler, ArtifactReturnHandler
from .target_controller_library_reveal import TargetControllerLibraryRevealHandler
from .actual_life_transfer import ActualLifeTransferHandler
from .artifact_exchange import ARTIFACT_EXCHANGE_CHOICE_HANDLERS
from .discarded_creature_zombie_copy import DiscardedCreatureZombieCopyHandler
from .mixed_owner_library import MixedOwnerLibraryChoiceHandler
from .public_zone_move_intent import OwnerBottomChoiceHandler
from .karazikar_attacks import AttackerControllerDrawLoseHandler
from .borg_assimilation import BorgAssimilationChoiceHandler
from .linked_discard_exile_token import LinkedDiscardExileTokenChoiceHandler
from .creature_damage_redirection_next_turn import CreatureDamageRedirectionNextTurnChoiceHandler
from .eye_for_an_eye import EyeForAnEyeSourceChoiceHandler
from .blight_punisher import BlightPunisherDispatchHandler, BlightPunisherOpponentChoiceHandler
from .monarch_combat_creatures import MonarchDamageTapStunHandler
from .tyvar_elf_loyalty import OptionalElfCounterUntapHandler
from .temporary_copy_subject import TemporaryCopySubjectChoiceHandler
from .temporary_occurrence_copy import TemporaryOccurrenceCopyChoiceHandler
from .object_selection import OBJECT_SELECTION_HANDLERS
from .hand_graveyard_land import HandGraveyardLandChoiceHandler
from .hand_entry_collections import PrivateHandCollectionHandler
from .cast_x_search_choice import CastXZoneSearchChoiceHandler
from .land_surplus import LandSurplusChoice
from .named_zone_search import NamedZoneSearchChoiceHandler
from .target_library_inspection import TargetLibraryInspectionHandler
from .target_library_order import TargetLibraryOrderHandler
from .shared_type_library import SharedTypeLibraryHandler
from .library_and_hand import LIBRARY_AND_HAND_CHOICE_HANDLERS
from .ordering import ORDERING_CHOICE_HANDLERS
from .fixed_top_order import FIXED_TOP_ORDER_HANDLERS
from .owner_library_position_choice import OwnerLibraryPositionChoiceHandler
from .targeted_graveyard_cast import TargetedGraveyardCastChoiceHandler
from .discarded_card_cast import DiscardedCardCastChoiceHandler
from .sphinx_mill_cast import SphinxMilledCastChoice
from .first_cast_reveal import FirstCastRevealHandler
from .narset_discard_reflexive import NarsetDiscardChoice
from .token_attack_play import TokenAttackExileHandler
from .ultimatum_search import UltimatumSearchChoice
from .florian_top_selection import FlorianTopSelectionHandler
from .graveyard_copy_cast import GRAVEYARD_COPY_HANDLERS
from .paid_upkeep_untap import PaidUntapHandler
from .untargeted_untap import FixedLandUntapChoiceHandler, MandatoryControlledCreatureUntapHandler
from .upkeep_fade_counter_tap import UpkeepFadeCounterTapChoiceHandler
from .tap_attack_result import TapAttackResultChoiceHandler
from .scry import SCRY_CHOICE_HANDLERS
from .surveil import SURVEIL_CHOICE_HANDLERS
from .fixed_library_selection import (
    FIXED_LIBRARY_SELECTION_CHOICE_HANDLERS,
)
from .payments import PAYMENT_CHOICE_HANDLERS
from .public_selection import PUBLIC_SELECTION_CHOICE_HANDLERS
from .scalar import SCALAR_CHOICE_HANDLERS
from .stack_targets import STACK_TARGET_CHOICE_HANDLERS
from .token_and_copy import TOKEN_AND_COPY_CHOICE_HANDLERS
from .role_tokens import ROLE_TOKEN_CHOICE_HANDLERS
from .damage_dealer_token import DamageDealerTokenChoiceHandler
from .attached_role_batch import AttachedRoleBatchChoiceHandler
from .manifest import MANIFEST_CHOICE_HANDLERS
from .cloak_library import CLOAK_CHOICE_HANDLERS
from .damage_prevention import DAMAGE_PREVENTION_CHOICE_HANDLERS
from .conditional_draw import CONDITIONAL_DRAW_CHOICE_HANDLERS
from .resolution_condition import PUBLIC_RESOLUTION_CONDITION_HANDLERS
from .ordered_type_sacrifice import OrderedTypeSacrificeHandler
from .event_counter_threshold import EventCounterThresholdHandler
from .life_gain_counter_reset import LifeGainCounterResetHandler, SourceCounterTokenReleaseHandler
from .stack_counter_followup import STACK_COUNTER_FOLLOWUP_HANDLERS
from .optional_draw import OPTIONAL_DRAW_CHOICE_HANDLERS
from .optional_counter_placement import (
    OPTIONAL_COUNTER_PLACEMENT_CHOICE_HANDLERS,
)
from .optional_effect import OPTIONAL_EFFECT_CHOICE_HANDLERS
from .death_return import DEATH_RETURN_CHOICE_HANDLERS
from .self_counter_keyword_actions import (
    SELF_COUNTER_KEYWORD_ACTION_HANDLERS,
)
from .bolster import BOLSTER_CHOICE_HANDLERS
from .modular import MODULAR_CHOICE_HANDLERS
from .fixed_counter_movement import FixedCounterMovementHandler
from .controlled_counter_action import ControlledCounterAction, SelectedGreatestLoss
from .departure_counter_transfer import DepartureCounterTransferHandler
from .time_travel import TimeTravelHandler
from .hand_suspend import HandSuspend
from .controlled_arrival_proliferate import ControlledArrivalProliferateHandler
from .rad_two_or_proliferate import RadTwoOrProliferateHandler
from .source_counter_distribution import SourceCounterDistributionHandler
from .player_counter_allocation import PlayerCounterAllocationHandler
from .voyage_exile import VoyageExileChoiceHandler
from .graft import GraftCounterMovementHandler
from .amass import AMASS_CHOICE_HANDLERS
from .apnap_commit import APNAP_COMMIT_CHOICE_HANDLERS
from .chosen_attack_turn import ChosenAttackTurnHandler
from .madness import MADNESS_CHOICE_HANDLERS
from .miracle import MiracleCastChoiceHandler
from .attacking_tokens import ATTACKING_TOKEN_CHOICE_HANDLERS
from .fixed_attacking_tokens import FixedAttackingTokenDestinationHandler
from .targeted_attack_die_copy import TargetedAttackDieCopyHandler
from .hand_inspection import HAND_INSPECTION_CHOICE_HANDLERS
from .connive import FixedConniveChoiceHandler
from .convoked_connive import ConvokedConniveChoiceHandler
from .recruit import FixedRecruitChoiceHandler
from .exploit import ExploitChoiceHandler
from .soulbond import SoulbondPairChoiceHandler
from .ring import RingTemptationChoiceHandler
from .champion import ChampionExileChoiceHandler, ChampionReturnChoiceHandler
from .cipher import CipherEncodingChoiceHandler
from .discard_results import DiscardResultDrawHandler
from .optional_whole_hand_redraw import OptionalWholeHandRedrawHandler
from .hand_library_redraw import HandLibraryRedrawHandler
from .fixed_hand_putback import FixedHandPutbackHandler
from .linked_exile_copy import LINKED_COPY_HANDLERS
from .linked_hand_mana import LinkedHandImprintChoice, LinkedInstantImprintChoice, LinkedNonlandImprintChoice, TokenImprintChoice
from .colored_hand_reveals import ColoredHandRevealChoiceHandler
from .graveyard_return import GraveyardReturnChoiceHandler
from .targeted_graveyard_exile import TargetedGraveyardExileChoiceHandler
from .qualified_library_cast import QualifiedLibraryCastChoice
from .optional_entry_tap_proliferate import OptionalEntryTapProliferateChoice
from .keep_permanents_by_type import KeepPermanentsByTypeHandler
from .yangchen_chapter_one import YangchenChapterOneHandler


def round_source(query, stack, controller, program):
    """Check the resolving snapshot without granting keyword admission."""
    source = query.stack_object(stack)
    if (sum(row.ref == stack for row in getattr(query, "stack_rows", ())) > 1
            or source is not None and (source.ref != stack or source.controller != controller
                                       or (source.semantic_key or "") != (program or ""))):
        raise SemanticChoiceError("Ambiguous or stale resolving round source")
    return source


def _nonland_exile_handlers():
    from .shuffled_nonland_reveal import shuffled_nonland_handlers

    return (
        *shuffled_nonland_handlers(),
        DiscoverScanHandler(
            NONLAND_SCAN_OPERATION, 'choice.library.exile-until-nonland.v1',
            rule_references=('400.7j', '608.2c', '701.13a'),
            capability_dependencies=(NONLAND_SCAN_CAPABILITY,),
            replay_fixture='first-nonland-exile-and-optional-cast',
        ),
        DiscoverScanHandler(
            NONLAND_SCAN_STEP_OPERATION, 'choice.library.exile-until-nonland-step.v1',
            rule_references=('400.7j', '608.2c', '701.13a'),
            capability_dependencies=(NONLAND_SCAN_CAPABILITY,),
            replay_fixture='first-nonland-exile-and-optional-cast',
        ),
        DiscoverCastChoiceHandler(
            NONLAND_SCAN_CAST_OPERATION, 'choice.library.exile-until-nonland-cast.v1',
            rule_references=('400.7j', '608.2d', '608.2g'),
            capability_dependencies=(NONLAND_SCAN_CAPABILITY,),
            mutation_path=('DiscoverCastIntent',),
            replay_fixture='first-nonland-exile-and-optional-cast',
        ),
    )


def _native_battlefield_choices():
    from ..rules.attachment_reassignment import AttachmentReassignmentHandler
    from ..rules.countered_death_land import CounteredDeathLandHandler
    from ..rules.current_base_power_counters import CurrentBasePowerCounterHandler

    return AttachmentReassignmentHandler(), CounteredDeathLandHandler(), CurrentBasePowerCounterHandler()


_LINKED_SELECTION_HANDLERS = (
    DiscardedCardCastChoiceHandler(), SphinxMilledCastChoice(), FirstCastRevealHandler(),
    NarsetDiscardChoice(), TokenAttackExileHandler(), UltimatumSearchChoice(), FlorianTopSelectionHandler(),
)


_SOURCE_RESULT_HANDLERS = (
    BorgAssimilationChoiceHandler,
    MonarchDamageTapStunHandler,
    OptionalElfCounterUntapHandler,
    HandGraveyardLandChoiceHandler,
    DiscardedCreatureZombieCopyHandler,
    MixedOwnerLibraryChoiceHandler,
    OwnerBottomChoiceHandler,
    AttackerControllerDrawLoseHandler,
    CastXNonlandHandler,
    CastXCreatureRevealHandler,
    DamageDiscardSacrificeHandler,
    LootSpellDiscardLifeChoice,
    OptionalHandPlotChoice,
    SagaTreasureSacrificeChoice,
    ShrineRevealEntryChoice,
    DackFaydenHelpingHandChoice,
    AuroraAwakenerVividChoice,
    MixedTargetOrderedResultsChoice,
    PlayerGraveyardSelectedShuffleChoice,
)


def _source_result_handlers():
    return (*(handler() for handler in _SOURCE_RESULT_HANDLERS), *SACRIFICED_SOURCE_INHERITANCE_HANDLERS)


@lru_cache(maxsize=1)
def default_semantic_choice_registry() -> SemanticChoiceRegistry:
    return SemanticChoiceRegistry(
        (
            ExtortChoiceHandler(),
            ManaContributionDrawHandler(),
            SecretNumberExtremesHandler(),
            AnnouncedPermanentRevealHandler(),
            FixedAttackingTokenDestinationHandler(),
            TargetedAttackDieCopyHandler(),
            TargetPermanentShuffleRevealHandler(),
            OpponentShuffleTopPartitionHandler(),
            FameFortuneChoiceHandler(),
            PlanarVoteHandler(),
            RedDiscardHandler(),
            ArtifactReturnHandler(),
            TargetControllerLibraryRevealHandler(),
            CompositionOrderHandler(),
            MutateMergeChoiceHandler(),
            ActualLifeTransferHandler(),
            TemporaryCopySubjectChoiceHandler(),
            TemporaryOccurrenceCopyChoiceHandler(),
            DiscardResultDrawHandler(),
            OptionalWholeHandRedrawHandler(),
            HandLibraryRedrawHandler(),
            FixedHandPutbackHandler(),
            LinkedHandImprintChoice(),
            LinkedInstantImprintChoice(),
            TokenImprintChoice(),
            TokenImprintChoice(operation="choose_creature_imprint", handler_id="choice.hand.creature-imprint.v1"),
            LinkedNonlandImprintChoice(),
            ColoredHandRevealChoiceHandler(),
            GraveyardReturnChoiceHandler(),
            TargetedGraveyardExileChoiceHandler(),
            QualifiedLibraryCastChoice(), OptionalEntryTapProliferateChoice(),
            *CREATED_TOKEN_COUNTER_HANDLERS,
            *CREATED_TOKEN_ATTACHMENT_HANDLERS,
            *CREATED_ENTRY_AURA_ATTACHMENT_HANDLERS,
            EquipmentUnattachProtectionHandler(),
            *INCUBATE_HANDLERS,
            SequentialInvestigateHandler(),
            SourceEndureChoiceHandler(),
            DepartingXPaymentHandler(),
            NameStickerChoiceHandler(),
            BudgetedHandGraveyardCastHandler(),
            FixedBlightChoiceHandler(),
            DiscoverScanHandler(),
            DiscoverScanHandler('discover_step','choice.library.discover-step.v1'),
            DiscoverCastChoiceHandler(),
            DiscoverCastChoiceHandler('discover_finish','choice.library.discover-finish.v1'),
            DiscoverCastChoiceHandler(
                BARGAIN_SEARCH_CAST_OPERATION, 'choice.library.bargained-private-search-cast.v1',
                rule_references=('202.3', '400.7', '406.3', '608.2g', '702.166a'),
                capability_dependencies=BARGAIN_SEARCH_CAPABILITIES,
                private_data=('searched exile incarnation', 'cast options'),
                mutation_path=('DiscoverCastIntent', 'ZoneMoveIntent'),
                replay_fixture='bargained-private-search-resolving-cast',
                test_modules=('tests.test_bargain_private_search',),
            ),
            *_nonland_exile_handlers(),
            *QUALIFIED_SCAN_HANDLERS,
            *STACK_COUNTER_NAME_SCAN_HANDLERS,
            *FIXED_TOP_EXILE_HANDLERS,
            OpponentTotalFreeCastHandler(),
            OpponentTotalExileOnlyHandler(),
            HideawayPlayChoiceHandler(),
            *REPEATED_LIBRARY_EXILE_HANDLERS,
            VariableLibrarySelectionHandler(),
            RevealUntilLibrarySelectionHandler(), OpponentLandPrefixChoiceHandler(),
            *ONE_REVEALED_CARD_PLACEMENT_HANDLERS,
            RevealedCreatureStatisticsHandler(),
            *ARTIFACT_EXCHANGE_CHOICE_HANDLERS,
            *_source_result_handlers(),
            ArtifactSearchExchangeChoiceHandler(),
            LibraryCreatureArrivalChoiceHandler(),
            LibraryLandArrivalReturnHandler(),
            *SCALAR_CHOICE_HANDLERS,
            *OBJECT_SELECTION_HANDLERS,
            PrivateHandCollectionHandler(),
            NamedZoneSearchChoiceHandler(),
            CastXZoneSearchChoiceHandler(),
            LandSurplusChoice(),
            TargetLibraryInspectionHandler(),
            TargetLibraryOrderHandler(),
            SharedTypeLibraryHandler(),
            *LIBRARY_AND_HAND_CHOICE_HANDLERS,
            *ORDERING_CHOICE_HANDLERS,
            *FIXED_TOP_ORDER_HANDLERS,
            OwnerLibraryPositionChoiceHandler(),
            TargetedGraveyardCastChoiceHandler(),
            *_LINKED_SELECTION_HANDLERS,
            *GRAVEYARD_COPY_HANDLERS,
            *LINKED_COPY_HANDLERS,
            FixedLandUntapChoiceHandler(),
            UpkeepFadeCounterTapChoiceHandler(),
            PaidUntapHandler(),
            MandatoryControlledCreatureUntapHandler(),
            TapAttackResultChoiceHandler(),
            ControlRecipientChoiceHandler(),
            TargetLandTypeChoiceHandler(),
            ChosenCounterRemovalHandler(),
            ChosenCounterPlacementHandler(),
            ControlledAttachmentSetChoiceHandler(),
            DwarfEquipmentChoiceHandler(),
            PaidVehicleEquipmentSearchHandler(),
            OtherCreatureStatCounterSetHandler(),
            *_native_battlefield_choices(),
            CapturedDrawKeywordGrantHandler(),
            CapturedCounterKeywordGrantHandler(),
            *SCRY_CHOICE_HANDLERS,
            *SURVEIL_CHOICE_HANDLERS,
            *FIXED_LIBRARY_SELECTION_CHOICE_HANDLERS,
            PublicLibraryPilesHandler(),
            *PAYMENT_CHOICE_HANDLERS,
            *PUBLIC_SELECTION_CHOICE_HANDLERS,
            *STACK_TARGET_CHOICE_HANDLERS,
            *TOKEN_AND_COPY_CHOICE_HANDLERS,
            *ROLE_TOKEN_CHOICE_HANDLERS,
            DamageDealerTokenChoiceHandler(),
            AttachedRoleBatchChoiceHandler(),
            *MANIFEST_CHOICE_HANDLERS,
            *CLOAK_CHOICE_HANDLERS,
            *DAMAGE_PREVENTION_CHOICE_HANDLERS,
            *CONDITIONAL_DRAW_CHOICE_HANDLERS,
            *PUBLIC_RESOLUTION_CONDITION_HANDLERS,
            OrderedTypeSacrificeHandler(),
            EventCounterThresholdHandler(),
            LifeGainCounterResetHandler(),
            SourceCounterTokenReleaseHandler(),
            *STACK_COUNTER_FOLLOWUP_HANDLERS,
            *OPTIONAL_DRAW_CHOICE_HANDLERS,
            *OPTIONAL_COUNTER_PLACEMENT_CHOICE_HANDLERS,
            *OPTIONAL_EFFECT_CHOICE_HANDLERS,
            *DEATH_RETURN_CHOICE_HANDLERS,
            *SELF_COUNTER_KEYWORD_ACTION_HANDLERS,
            *BOLSTER_CHOICE_HANDLERS,
            *MODULAR_CHOICE_HANDLERS,
            GraftCounterMovementHandler(),
            FixedCounterMovementHandler(),
            ControlledCounterAction(),
            SelectedGreatestLoss(),
            DepartureCounterTransferHandler(),
            TimeTravelHandler(),
            HandSuspend(),
            ControlledArrivalProliferateHandler(),
            RadTwoOrProliferateHandler(),
            SourceCounterDistributionHandler(),
            *_selection_and_replacement_handlers(),
        )
    ).freeze()


def _selection_and_replacement_handlers():
    from .combat_triggers_07_choices import (
        MirkoEndStepReanimateChoiceHandler,
        YaoGuaiEtbDestroyChoiceHandler,
    )
    from .combat_triggers_07_choices import (
        FathomFleetCaptainAttackChoiceHandler,
        HavocEaterEtbChoiceHandler,
    )
    from .defending_hand_sneak_attack import DEFENDING_HAND_SNEAK_ATTACK_CHOICE_HANDLERS
    from .tokens_counters_14_choices import BoltbenderRetargetChoiceHandler
    from .tokens_counters_04_choices import (
        AdmiralBrassReanimateChoiceHandler,
        MotherlodeAttackPayChoiceHandler,
        MotherlodeEtbEnergyChoiceHandler,
        MotherlodeReflexiveTargetChoiceHandler,
        ShaunAttackCopyChoiceHandler,
        ShaunAttackCopyDestChoiceHandler,
    )
    from .tokens_counters_09_choices import SynthAttackExileChoiceHandler
    from .bounce_exile_06_choices import (
        SteamboatAttackExileChoiceHandler,
        SteamboatEtbExileChoiceHandler,
    )
    from .mana_casting_06_choices import PerceptionBobbleheadChoiceHandler
    from .tokens_counters_03_choices import (
        CounterpointChoiceHandler,
        Vault112Chapter3ChoiceHandler,
        Vault11SecretVoteChoiceHandler,
    )
    from .combat_triggers_03_choices import InnocuousResearcherEndStepChoiceHandler
    from .modal_spells_03_choices import DayOfTheMoonChoiceHandler
    from .mana_casting_06_choices import RenegadeSilentEndStepChoiceHandler
    from .combat_triggers_09_choices import LonisRevealPutChoiceHandler
    from .static_control_01_choices import P2_B1_16_CHOICE_HANDLERS
    from .tokens_counters_13_choices import T45UpkeepPayAndCounterChoiceHandler
    from .static_control_03_choices import P2_B2_02_CHOICE_HANDLERS
    from .draw_library_08_choices import P2_B2_16_CHOICE_HANDLERS
    from .draw_library_02_choices import DispersalBounceAndDiscardChoiceHandler
    from .combat_triggers_09_choices import TaggerdyBattalionEntryChoiceHandler
    from .draw_library_04_choices import (
        MissionBriefingChoiceHandler,
        MobVerdictSecretCouncilChoiceHandler,
    )
    from .draw_library_08_choices import ClavilenoAttackChoiceHandler
    from .bounce_exile_03_choices import P2_B2_09_CHOICE_HANDLERS
    from .tokens_counters_05_choices import (
        CurseOfFenricCh1ChoiceHandler,
        CurseOfFenricCh2ChoiceHandler,
        CurseOfFenricCh3ChoiceHandler,
        DayOfTheDoctorCh4ChoiceHandler,
    )
    from .mana_casting_06_choices import (
        BillPottsCopyChoiceHandler,
        ClaraPreGameColorChoiceHandler,
    )
    from .tokens_counters_10_choices import CharnelSerenadeReanimateChoiceHandler
    from .tokens_counters_05_choices import P2_B2_10_CHOICE_HANDLERS
    from .modal_spells_04_choices import DoomsdayConfluenceChoiceHandler
    from .combat_triggers_01_choices import (
        NacatlWarPrideAttackChoiceHandler,
        UnexplainedAbsenceChoiceHandler,
    )
    from .bounce_exile_01_choices import P2_B2_14_CHOICE_HANDLERS
    from .tokens_counters_08_choices import P2_B2_18_CHOICE_HANDLERS
    from .mana_casting_06_choices import P2_B2_34_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B2_22_CHOICE_HANDLERS
    from .damage_removal_05_choices import (
        EnsnaredMaraCastChoiceHandler,
        EnsnaredMaraVillainousChoiceHandler,
        GreatIntelligenceDiscardChoiceHandler,
        GreatIntelligenceHandCastChoiceHandler,
        GreatIntelligenceVillainousChoiceHandler,
        HuntedByTheFamilyChoiceHandler,
    )
    from .combat_triggers_10_choices import P2_B2_25_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B2_27_CHOICE_HANDLERS
    from .draw_library_08_choices import P2_B2_21_CHOICE_HANDLERS
    from .tokens_counters_14_choices import P2_B2_28_CHOICE_HANDLERS
    from .tokens_counters_06_choices import P2_B2_30_CHOICE_HANDLERS
    from .static_control_06_choices import P2_B2_26_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B2_31_CHOICE_HANDLERS
    from .tokens_counters_11_choices import P2_B2_32_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B2_35_CHOICE_HANDLERS
    from .draw_library_08_choices import P2_B2_37_CHOICE_HANDLERS
    from .mana_casting_06_choices import P2_B2_43_CHOICE_HANDLERS
    from .tokens_counters_14_choices import P2_B2_49_CHOICE_HANDLERS
    from .static_control_09_choices import GallifreyUpkeepPutChoiceHandler
    from .combat_triggers_11_choices import P2_B2_41_CHOICE_HANDLERS
    from .mana_casting_03_choices import P2_B2_45_CHOICE_HANDLERS
    from .combat_triggers_04_choices import P2_B2_39_CHOICE_HANDLERS
    from .tokens_counters_14_choices import P2_B2_53_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B2_51_CHOICE_HANDLERS
    from .bounce_exile_06_choices import P2_B2_33_CHOICE_HANDLERS
    from .tokens_counters_04_choices import P2_B3_07_CHOICE_HANDLERS
    from .static_control_11_choices import P2_B3_03_CHOICE_HANDLERS
    from .static_control_04_choices import P2_B3_15_CHOICE_HANDLERS
    from .draw_library_01_choices import P2_B3_16_CHOICE_HANDLERS
    from .draw_library_03_choices import P2_B3_05_CHOICE_HANDLERS
    from .mana_casting_06_choices import P2_B3_10_CHOICE_HANDLERS
    from .draw_library_galadriel_gandalf_choices import P2_B3_14_CHOICE_HANDLERS
    from .mana_casting_05_choices import P2_B3_02_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B3_11_CHOICE_HANDLERS
    from .mana_casting_04_choices import P2_B3_08_CHOICE_HANDLERS
    from .damage_removal_02_choices import P2_B3_09_CHOICE_HANDLERS
    from .bounce_exile_02_choices import P2_B3_04_CHOICE_HANDLERS
    from .tokens_counters_07_choices import P2_B3_06_CHOICE_HANDLERS
    from .combat_triggers_03_choices import P2_B3_01_CHOICE_HANDLERS
    from .draw_library_01_choices import P2_B3_13_CHOICE_HANDLERS
    from .draw_library_travel_azor_choices import P2_B3_19_CHOICE_HANDLERS
    from .mana_casting_07_choices import P2_B3_23_CHOICE_HANDLERS
    from .damage_removal_07_choices import P2_B3_27_CHOICE_HANDLERS
    from .bounce_exile_03_choices import P2_B3_30_CHOICE_HANDLERS
    from .mana_casting_07_choices import P2_B3_17_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B3_18_CHOICE_HANDLERS
    from .combat_triggers_05_choices import P2_B3_24_CHOICE_HANDLERS
    from .tokens_counters_03_choices import P2_B3_21_CHOICE_HANDLERS
    from .damage_removal_phyresis_cruel_choices import P2_B3_26_CHOICE_HANDLERS
    from .modal_spells_01_choices import P2_B3_20_CHOICE_HANDLERS
    from .tokens_counters_15_choices import P2_B3_22_CHOICE_HANDLERS
    from .mana_casting_04_choices import P2_B3_39_CHOICE_HANDLERS
    from .bounce_exile_06_choices import P2_B3_41_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B3_38_CHOICE_HANDLERS
    from .static_control_07_choices import P2_B3_32_CHOICE_HANDLERS
    from .static_control_07_choices import P2_B3_31_CHOICE_HANDLERS
    from .tokens_counters_15_choices import P2_B3_44_CHOICE_HANDLERS
    from .mana_casting_05_choices import P2_B3_33_CHOICE_HANDLERS
    from .reanimate_graveyard_02_choices import P2_B3_35_CHOICE_HANDLERS
    from .tokens_counters_09_choices import P2_B3_45_CHOICE_HANDLERS
    from .damage_removal_15_choices import P2_B3_54_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B3_40_CHOICE_HANDLERS
    from .tokens_counters_08_choices import P2_B3_42_CHOICE_HANDLERS
    from .tokens_counters_04_choices import P2_B3_43_CHOICE_HANDLERS
    from .static_control_06_choices import P2_B3_34_CHOICE_HANDLERS
    from .bounce_exile_04_choices import P2_B3_37_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B3_36_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B3_59_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B4_01_CHOICE_HANDLERS
    from .static_control_04_choices import P2_B3_53_CHOICE_HANDLERS
    from .static_control_03_choices import P2_B3_56_CHOICE_HANDLERS
    from .combat_triggers_02_choices import P2_B3_47_CHOICE_HANDLERS
    from .draw_library_03_choices import P2_B3_52_CHOICE_HANDLERS
    from .damage_removal_03_choices import P2_B3_48_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B3_46_CHOICE_HANDLERS
    from .modal_spells_03_choices import P2_B3_49_CHOICE_HANDLERS
    from .damage_removal_04_choices import P2_B3_55_CHOICE_HANDLERS
    from .static_control_05_choices import P2_B3_58_CHOICE_HANDLERS
    from .combat_triggers_04_choices import P2_B3_50_CHOICE_HANDLERS
    from .static_control_06_choices import P2_B3_57_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B3_60_CHOICE_HANDLERS
    from .life_of_the_party_choices import LIFE_OF_THE_PARTY_CHOICE_HANDLERS
    from .bounce_exile_05_choices import P2_B3_51_CHOICE_HANDLERS
    from .static_control_07_choices import P2_B4_02_CHOICE_HANDLERS
    from .damage_removal_11_choices import P2_B4_07_CHOICE_HANDLERS
    from .draw_library_06_choices import P2_B4_11_CHOICE_HANDLERS
    from .tokens_counters_14_choices import P2_B4_04_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B4_05_CHOICE_HANDLERS
    from .static_control_11_choices import P2_B4_10_CHOICE_HANDLERS
    from .damage_removal_12_choices import P2_B4_14_CHOICE_HANDLERS
    from .tokens_counters_01_choices import P2_B4_06_CHOICE_HANDLERS
    from .damage_removal_13_choices import P2_B4_08_CHOICE_HANDLERS
    from .draw_library_06_choices import P2_B4_15_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B4_16_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B4_03_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B4_09_CHOICE_HANDLERS
    from .draw_library_02_choices import P2_B4_13_CHOICE_HANDLERS
    from .tokens_counters_07_choices import P2_B4_17_CHOICE_HANDLERS
    from .damage_removal_14_choices import P2_B4_18_CHOICE_HANDLERS
    from .draw_library_06_choices import P2_B4_23_CHOICE_HANDLERS
    from .tokens_counters_09_choices import P2_B4_19_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B4_12_CHOICE_HANDLERS
    from .bounce_exile_04_choices import P2_B4_20_CHOICE_HANDLERS
    from .combat_triggers_09_choices import P2_B4_25_CHOICE_HANDLERS
    from .tokens_counters_06_choices import P2_B4_30_CHOICE_HANDLERS
    from .damage_removal_07_choices import P2_B4_26_CHOICE_HANDLERS
    from .static_control_10_choices import P2_B4_33_CHOICE_HANDLERS
    from .tokens_counters_10_choices import P2_B4_27_CHOICE_HANDLERS
    from .combat_triggers_12_choices import P2_B4_28_CHOICE_HANDLERS
    from .bounce_exile_06_choices import P2_B4_32_CHOICE_HANDLERS
    from .modal_spells_02_choices import P2_B4_34_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B4_35_CHOICE_HANDLERS
    from .combat_triggers_02_choices import P2_B4_37_CHOICE_HANDLERS
    from .damage_removal_16_choices import P2_B4_46_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B4_59_CHOICE_HANDLERS
    from .draw_library_03_choices import P2_B4_45_CHOICE_HANDLERS
    from .static_control_04_choices import P2_B4_42_CHOICE_HANDLERS
    from .reanimate_graveyard_01_choices import P2_B4_54_CHOICE_HANDLERS
    from .tokens_counters_01_choices import P2_B4_52_CHOICE_HANDLERS
    from .static_control_ray_ruhan_choices import P2_B4_60_CHOICE_HANDLERS
    from .damage_removal_03_choices import P2_B4_55_CHOICE_HANDLERS
    from .bounce_exile_01_choices import P2_B5_15_CHOICE_HANDLERS
    from .damage_removal_13_choices import P2_B5_26_CHOICE_HANDLERS
    from .mana_casting_02_choices import P2_B5_36_CHOICE_HANDLERS
    from .draw_library_04_choices import P2_B5_46_CHOICE_HANDLERS
    from .bounce_exile_recruitment_bleed_choices import P2_B6_02_CHOICE_HANDLERS
    from .combat_triggers_goma_grave_choices import P2_B6_06_CHOICE_HANDLERS
    from .tokens_counters_07_choices import P2_B5_52_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B5_51_CHOICE_HANDLERS
    from .combat_triggers_04_choices import P2_B5_53_CHOICE_HANDLERS
    from .mana_casting_01_choices import P2_B5_54_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B6_01_CHOICE_HANDLERS
    from .combat_triggers_03_choices import P2_B5_33_CHOICE_HANDLERS
    from .static_control_06_choices import P2_B5_39_CHOICE_HANDLERS
    from .tokens_counters_02_choices import P2_B5_38_CHOICE_HANDLERS
    from .static_control_01_choices import P2_B5_18_CHOICE_HANDLERS
    from .combat_triggers_01_choices import P2_B5_06_CHOICE_HANDLERS
    from .damage_removal_04_choices import P2_B5_03_CHOICE_HANDLERS
    from .bounce_exile_03_choices import P2_B5_02_CHOICE_HANDLERS
    from .combat_triggers_05_choices import P2_B5_19_CHOICE_HANDLERS
    from .damage_removal_05_choices import P2_B5_01_CHOICE_HANDLERS
    from .static_control_doctor_la_choices import P2_B5_08_CHOICE_HANDLERS
    from .tokens_counters_shields_support_choices import P2_B5_09_CHOICE_HANDLERS
    from .bounce_exile_04_choices import P2_B5_12_CHOICE_HANDLERS
    from .static_control_dominion_first_choices import P2_B5_07_CHOICE_HANDLERS
    from .mana_casting_04_choices import P2_B5_11_CHOICE_HANDLERS
    from .combat_triggers_scout_trickster_choices import P2_B5_17_CHOICE_HANDLERS
    from .combat_triggers_09_choices import P2_B5_10_CHOICE_HANDLERS
    from .static_control_07_choices import P2_B5_16_CHOICE_HANDLERS
    from .static_control_05_choices import P2_B5_13_CHOICE_HANDLERS
    from .static_control_heroic_beast_choices import P2_B5_14_CHOICE_HANDLERS
    from .static_control_03_choices import P2_B5_23_CHOICE_HANDLERS
    from .static_control_marvel_panther_choices import P2_B5_22_CHOICE_HANDLERS
    from .tokens_counters_03_choices import P2_B5_20_CHOICE_HANDLERS
    from .bounce_exile_murdock_pick_choices import P2_B5_30_CHOICE_HANDLERS
    from .mana_casting_07_choices import P2_B5_34_CHOICE_HANDLERS
    from .damage_removal_08_choices import P2_B5_44_CHOICE_HANDLERS
    from .damage_removal_10_choices import P2_B5_45_CHOICE_HANDLERS
    from .mana_casting_05_choices import P2_B5_47_CHOICE_HANDLERS
    from .tokens_counters_14_choices import P2_B5_43_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B5_48_CHOICE_HANDLERS
    from .draw_library_06_choices import P2_B5_27_CHOICE_HANDLERS
    from .combat_triggers_07_choices import P2_B5_24_CHOICE_HANDLERS
    from .static_control_hyperion_mister_choices import P2_B5_29_CHOICE_HANDLERS
    from .damage_removal_02_choices import P2_B5_25_CHOICE_HANDLERS
    from .tokens_counters_13_choices import P2_B5_32_CHOICE_HANDLERS
    from .combat_triggers_wisecrack_x_choices import P2_B5_35_CHOICE_HANDLERS
    from .damage_removal_powerful_rhino_choices import P2_B5_31_CHOICE_HANDLERS
    from .mana_casting_06_choices import P2_B5_57_CHOICE_HANDLERS
    from .modal_spells_03_choices import P2_B5_41_CHOICE_HANDLERS
    from .modal_spells_01_choices import P2_B5_40_CHOICE_HANDLERS
    from .damage_removal_01_choices import P2_B5_42_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B5_50_CHOICE_HANDLERS
    from .tokens_counters_lost_match_choices import P2_B5_49_CHOICE_HANDLERS
    from .damage_removal_11_choices import P2_B5_21_CHOICE_HANDLERS
    from .reanimate_graveyard_02_choices import P2_B5_28_CHOICE_HANDLERS
    from .static_control_day_metamorphose_choices import P2_B5_37_CHOICE_HANDLERS
    from .static_control_judgment_sahagin_choices import P2_B5_58_CHOICE_HANDLERS
    from .static_control_lo_pipsqueak_choices import P2_B5_55_CHOICE_HANDLERS
    from .mana_casting_ruinous_tui_choices import P2_B5_56_CHOICE_HANDLERS
    from .damage_removal_band_time_choices import P2_B5_60_CHOICE_HANDLERS
    from .static_control_joraga_fiery_choices import P2_B5_59_CHOICE_HANDLERS
    from .damage_removal_fire_necrotic_choices import P2_B6_03_CHOICE_HANDLERS
    from .tokens_counters_11_choices import P2_B6_08_CHOICE_HANDLERS
    from .static_control_pyrophobia_trueheart_choices import P2_B6_07_CHOICE_HANDLERS
    from .damage_removal_09_choices import P2_B6_11_CHOICE_HANDLERS
    from .mana_casting_03_choices import P2_B6_12_CHOICE_HANDLERS
    from .mana_casting_kaervek_laughing_choices import P2_B6_19_CHOICE_HANDLERS
    from .damage_removal_purphoros_steer_choices import P2_B6_21_CHOICE_HANDLERS
    from .damage_removal_10_choices import P2_B6_22_CHOICE_HANDLERS
    from .static_control_battlefield_misthios_choices import P2_B6_23_CHOICE_HANDLERS
    from .tokens_counters_rooftop_afterlife_choices import P2_B6_24_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B6_25_CHOICE_HANDLERS
    from .damage_removal_09_choices import P2_B6_26_CHOICE_HANDLERS
    from .static_control_elrond_fear_choices import P2_B6_27_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B6_30_CHOICE_HANDLERS
    from .damage_removal_witnesses_projektor_choices import P2_B6_20_CHOICE_HANDLERS
    from .modal_spells_05_choices import P2_B6_28_CHOICE_HANDLERS
    from .tokens_counters_11_choices import P2_B6_29_CHOICE_HANDLERS
    from .mana_casting_03_choices import P2_B4_24_CHOICE_HANDLERS
    from .reanimate_graveyard_02_choices import P2_B4_21_CHOICE_HANDLERS
    from .tokens_counters_06_choices import P2_B4_29_CHOICE_HANDLERS
    from .damage_removal_09_choices import P2_B4_31_CHOICE_HANDLERS
    from .combat_triggers_07_choices import P2_B4_22_CHOICE_HANDLERS
    from .damage_removal_14_choices import P2_B4_49_CHOICE_HANDLERS
    from .damage_removal_12_choices import P2_B4_43_CHOICE_HANDLERS
    from .damage_removal_17_choices import P2_B4_44_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B4_48_CHOICE_HANDLERS
    from .static_control_01_choices import P2_B4_41_CHOICE_HANDLERS
    from .combat_triggers_05_choices import P2_B4_38_CHOICE_HANDLERS
    from .modal_spells_05_choices import P2_B4_36_CHOICE_HANDLERS
    from .damage_removal_15_choices import P2_B4_50_CHOICE_HANDLERS
    from .static_control_karmic_seal_choices import P2_B4_47_CHOICE_HANDLERS
    from .damage_removal_18_choices import P2_B4_39_CHOICE_HANDLERS
    from .static_control_02_choices import P2_B4_53_CHOICE_HANDLERS
    from .modal_spells_04_choices import P2_B4_40_CHOICE_HANDLERS
    from .damage_removal_06_choices import P2_B4_51_CHOICE_HANDLERS
    from .tokens_counters_08_choices import P2_B4_56_CHOICE_HANDLERS
    from .damage_removal_lash_martyr_choices import P2_B4_58_CHOICE_HANDLERS
    from .tokens_counters_05_choices import P2_B4_57_CHOICE_HANDLERS
    from .static_control_good_cantankerous_choices import P2_B5_05_CHOICE_HANDLERS
    from .bounce_exile_02_choices import P2_B5_04_CHOICE_HANDLERS
    from .damage_removal_18_choices import P2_B6_04_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B6_05_CHOICE_HANDLERS
    from .tokens_counters_13_choices import P2_B6_09_CHOICE_HANDLERS
    from .damage_removal_insatiable_killing_choices import P2_B6_10_CHOICE_HANDLERS
    from .tokens_counters_13_choices import P2_B6_13_CHOICE_HANDLERS
    from .mana_casting_01_choices import P2_B6_14_CHOICE_HANDLERS
    from .draw_library_02_choices import P2_B6_15_CHOICE_HANDLERS
    from .general_effects_curator_deepfathom_choices import P2_B6_16_CHOICE_HANDLERS
    from .damage_removal_druidic_faerie_choices import P2_B6_17_CHOICE_HANDLERS
    from .damage_removal_faerie_ill_choices import P2_B6_18_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B6_31_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B6_32_CHOICE_HANDLERS
    from .static_control_ugl_cannot_choices import P2_B6_33_CHOICE_HANDLERS
    from .damage_removal_17_choices import P2_B6_34_CHOICE_HANDLERS
    from .tokens_counters_09_choices import P2_B6_35_CHOICE_HANDLERS
    from .modal_spells_02_choices import P2_B6_36_CHOICE_HANDLERS
    from .tokens_counters_10_choices import P2_B6_37_CHOICE_HANDLERS
    from .damage_removal_08_choices import P2_B6_39_CHOICE_HANDLERS
    from .static_control_tandem_porcelain_choices import P2_B6_40_CHOICE_HANDLERS
    from .draw_library_anoint_compleat_choices import P2_B6_41_CHOICE_HANDLERS
    from .tokens_counters_13_choices import P2_B6_38_CHOICE_HANDLERS
    from .combat_triggers_12_choices import P2_B6_42_CHOICE_HANDLERS
    from .combat_triggers_enlarge_crypt_choices import P2_B6_43_CHOICE_HANDLERS
    from .damage_removal_15_choices import P2_B6_44_CHOICE_HANDLERS
    from .combat_triggers_feast_rampaging_choices import P2_B6_45_CHOICE_HANDLERS
    from .reanimate_graveyard_04_choices import P2_B6_46_CHOICE_HANDLERS
    from .combat_triggers_sokenzan_blessed_choices import P2_B6_47_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B6_48_CHOICE_HANDLERS
    from .tokens_counters_02_choices import P2_B6_49_CHOICE_HANDLERS
    from .reanimate_graveyard_wizard_dread_choices import P2_B6_50_CHOICE_HANDLERS
    from .tokens_counters_14_choices import P2_B6_51_CHOICE_HANDLERS
    from .static_control_moonlight_pirated_choices import P2_B6_52_CHOICE_HANDLERS
    from .bounce_exile_05_choices import P2_B6_53_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B6_54_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B6_55_CHOICE_HANDLERS
    from .damage_removal_15_choices import P2_B6_57_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B6_58_CHOICE_HANDLERS
    from .reanimate_graveyard_01_choices import P2_B6_60_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B6_56_CHOICE_HANDLERS
    from .damage_removal_07_choices import P2_B6_59_CHOICE_HANDLERS
    from .combat_triggers_tainted_take_choices import P2_B7_01_CHOICE_HANDLERS
    from .damage_removal_14_choices import P2_B7_02_CHOICE_HANDLERS
    from .damage_removal_16_choices import P2_B7_03_CHOICE_HANDLERS
    from .tokens_counters_11_choices import P2_B7_04_CHOICE_HANDLERS
    from .draw_library_04_choices import P2_B7_05_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B7_06_CHOICE_HANDLERS
    from .static_control_05_choices import P2_B7_07_CHOICE_HANDLERS
    from .damage_removal_12_choices import P2_B7_08_CHOICE_HANDLERS
    from .mana_casting_02_choices import P2_B7_09_CHOICE_HANDLERS
    from .draw_library_08_choices import P2_B7_10_CHOICE_HANDLERS
    from .damage_removal_16_choices import P2_B7_11_CHOICE_HANDLERS
    from .draw_library_08_choices import P2_B7_12_CHOICE_HANDLERS
    from .modal_spells_04_choices import P2_B7_13_CHOICE_HANDLERS
    from .static_control_10_choices import P2_B7_14_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B7_17_CHOICE_HANDLERS
    from .damage_removal_10_choices import P2_B7_18_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B7_24_CHOICE_HANDLERS
    from .tokens_counters_starnheim_stonebinder_choices import P2_B7_15_CHOICE_HANDLERS
    from .reanimate_graveyard_04_choices import P2_B7_16_CHOICE_HANDLERS
    from .mana_casting_05_choices import P2_B7_19_CHOICE_HANDLERS
    from .bounce_exile_05_choices import P2_B7_20_CHOICE_HANDLERS
    from .damage_removal_14_choices import P2_B7_21_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B7_22_CHOICE_HANDLERS
    from .damage_removal_06_choices import P2_B7_23_CHOICE_HANDLERS
    from .damage_removal_08_choices import P2_B7_25_CHOICE_HANDLERS
    from .mana_casting_04_choices import P2_B7_26_CHOICE_HANDLERS
    from .static_control_02_choices import P2_B7_29_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B7_30_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B7_27_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B7_28_CHOICE_HANDLERS
    from .static_control_02_choices import P2_B7_31_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B7_32_CHOICE_HANDLERS
    from .tokens_counters_10_choices import P2_B7_33_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B7_34_CHOICE_HANDLERS
    from .combat_triggers_09_choices import P2_B7_35_CHOICE_HANDLERS
    from .damage_removal_01_choices import P2_B7_36_CHOICE_HANDLERS
    from .damage_removal_11_choices import P2_B7_38_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B7_39_CHOICE_HANDLERS
    from .damage_removal_13_choices import P2_B7_40_CHOICE_HANDLERS
    from .damage_removal_16_choices import P2_B7_41_CHOICE_HANDLERS
    from .modal_spells_05_choices import P2_B7_42_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B7_37_CHOICE_HANDLERS
    from .scaled_counters_and_multi_bounce import SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS
    from .clue_end_step_and_exile_burn import CLUE_END_STEP_AND_EXILE_BURN_CHOICE_HANDLERS
    from .mass_sacrifice_and_spell_regrowth import MASS_SACRIFICE_AND_SPELL_REGROWTH_CHOICE_HANDLERS
    from .block_burn_and_escalate_modes import BLOCK_BURN_AND_ESCALATE_CHOICE_HANDLERS
    from .bounce_discard_mill_drain import BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS
    from .escalate_stat_modifiers import ESCALATE_STAT_MODIFIER_CHOICE_HANDLERS
    from .ally_forced_attack_and_player_board_ping import ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_CHOICE_HANDLERS
    from .damage_shield_renown_and_hand_discard import DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS
    from .greatest_toughness_draw_and_regrow_shrink import GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS
    from .upkeep_discard_and_cant_block_ping import UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS
    from .dragon_reveal_edict_and_attack_drain import DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS
    from .graveyard_exile_token_and_colorless_shield import GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_CHOICE_HANDLERS
    from .dragon_reveal_counter_and_scorn import DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS
    from .creature_damage_parry_and_combat_manifest import CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_HANDLERS
    from .end_step_bolster_and_toughness_fight import END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS
    from .warrior_hand_discard_and_attack_firebreathing import WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS
    from .roar_of_resistance import ROAR_OF_RESISTANCE_CHOICE_HANDLERS
    from .noncreature_tap_freeze_and_blocker_trample import NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_HANDLERS
    from .mill_regrow_pair_and_library_manifest import MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS
    from .no_regen_burn_and_unblocked_draw import NO_REGEN_BURN_AND_UNBLOCKED_DRAW_CHOICE_HANDLERS
    from .forced_block_lure_and_counter_scaled_burn import FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS
    from .modal_charm_and_graveyard_exile_growth import MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS
    from .entwine_land_animation_and_goblin_death_flip import ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS
    from .nonartifact_destroy_mill_and_combat_bounce import NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_CHOICE_HANDLERS
    from .upkeep_life_loss_token_and_color_anthem import UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_CHOICE_HANDLERS
    from .no_regen_scry_burn_and_aura_bounce import NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_CHOICE_HANDLERS
    from .spell_regrow_exile_and_enchantment_burn import SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS
    from .empty_hand_draw_replace_and_delayed_reanimate import BloodScrivenerChoiceHandler, RescueFromTheUnderworldChoiceHandler
    from .attack_bounce_cost_and_heroic_land_animation import ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_CHOICE_HANDLERS
    from .combat_damage_draw_and_upkeep_top_land import COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS
    from .power_toughness_lifegain_and_monocolor_block_lock import POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS
    from .graveyard_regrow_power_burn_and_combat_mass_bounce import GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS
    from .player_burn_discard_and_reanimate_mana_anthem import PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS
    from .upkeep_life_threshold_loss_and_etb_creature_fight import UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_CHOICE_HANDLERS
    from .plus_counter_transfer_and_mill_creature_draw import PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS
    from .opponent_cant_block_and_artifact_land_sacrifice_burn import OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS
    from .shuffle_top_free_cast_and_land_destroy_mill import SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS
    from .creature_counter_power_burn_and_color_pair_lifegain import CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS
    from .upkeep_top_spell_cast_and_guildmage_spell_copy import UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS
    from .charge_counter_spell_burn_and_zenith_exile_shuffle import CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS
    from .team_pump_must_block_and_destroy_shrink_others import TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS
    from .damage_redirect_shield_and_combat_damage_exile_mill import DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS
    from .graveyard_named_copy_exile_and_soulbond_attack_block_gate import GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS
    from .regrow_creature_edict_and_paired_pump_eot import REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS
    from .landfall_player_creature_burn_and_fling_smaller_ally import LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS
    from .unblocked_top_library_peek_and_counter_strip_pump import UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS
    from .exile_gy_power_burn_and_death_slime_token import EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS
    from .named_card_hand_discard_and_self_discard_strip import NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS
    from .nonhuman_protection_and_split_bounce_regrow_discard import NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS
    from .swamp_combat_discard_and_attacker_blocker_burn_freeze import SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS
    from .coin_flip_burn_and_empires_tap_steal import COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS
    from .empires_scaled_burn_and_soldier_token_swarm import EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS
    from .dispatch_extensions import extension_choice_handlers
    return (
        Vault112Chapter3ChoiceHandler(),
        Vault11SecretVoteChoiceHandler(),
        CounterpointChoiceHandler(),
        LonisRevealPutChoiceHandler(),
        *P2_B1_16_CHOICE_HANDLERS,
        *P2_B2_16_CHOICE_HANDLERS,
        *P2_B2_14_CHOICE_HANDLERS,
        SynthAttackExileChoiceHandler(),
        PerceptionBobbleheadChoiceHandler(),
        DayOfTheMoonChoiceHandler(),
        T45UpkeepPayAndCounterChoiceHandler(),
        PlayerCounterAllocationHandler(),
        VoyageExileChoiceHandler(),
        *AMASS_CHOICE_HANDLERS,
        KeepPermanentsByTypeHandler(),
        YangchenChapterOneHandler(),
        *APNAP_COMMIT_CHOICE_HANDLERS,
        ChosenAttackTurnHandler(),
        *MADNESS_CHOICE_HANDLERS,
        MiracleCastChoiceHandler(),
        *ATTACKING_TOKEN_CHOICE_HANDLERS,
        *HAND_INSPECTION_CHOICE_HANDLERS,
        FixedConniveChoiceHandler(), ConvokedConniveChoiceHandler(), FixedRecruitChoiceHandler(),
        ExploitChoiceHandler(),
        SoulbondPairChoiceHandler(),
        RingTemptationChoiceHandler(),
        ChampionExileChoiceHandler(),
        LinkedDiscardExileTokenChoiceHandler(),
        CreatureDamageRedirectionNextTurnChoiceHandler(),
        EyeForAnEyeSourceChoiceHandler(),
        BlightPunisherDispatchHandler(),
        BlightPunisherOpponentChoiceHandler(),
        CipherEncodingChoiceHandler(),
        ChampionReturnChoiceHandler(),
        SpreadingPlagueChoiceHandler(),
        GreatUncleanOneChoiceHandler(),
        IndulgentTormentorChoiceHandler(),
        SlaughterTheStrongChoiceHandler(),
        HostileNegotiationsChoiceHandler(),
        MurmursFromBeyondChoiceHandler(),
        PlungeSacrificeChoiceHandler(),
        PlungePayLifeChoiceHandler(),
        BalorArtifactSacrificeChoiceHandler(),
        DescendantsFurySacrificeChoiceHandler(),
        LazavCopyChoiceHandler(),
        ThousandMoonsSmithyTransformChoiceHandler(),
        AshlingEndStepPaymentChoiceHandler(),
        UnboundFlourishingRetargetChoiceHandler(),
        PlayerDrawManaTaxChoiceHandler(),
        EtbManaSpentReturnChoiceHandler(),
        MishraMeldChoiceHandler(),
        RedoubledStormsingerChoiceHandler(),
        EndStepSacrificeRevealLesserHandler(),
        IndustrialAdvancementSacrificeHandler(),
        IndustrialAdvancementSelectHandler(),
        BoonweaverGiantSearchHandler(),
        SycoraxVillainousChoiceHandler(),
        CaitSithLuckySlotsPumpHandler(),
        MysteriousStrangerExileHandler(),
        MysteriousStrangerCopyOfferHandler(),
        YaoGuaiEtbDestroyChoiceHandler(),
        MirkoEndStepReanimateChoiceHandler(),
        UnexplainedAbsenceChoiceHandler(),
        NacatlWarPrideAttackChoiceHandler(),
        HavocEaterEtbChoiceHandler(),
        FathomFleetCaptainAttackChoiceHandler(),
        *DEFENDING_HAND_SNEAK_ATTACK_CHOICE_HANDLERS,
        BoltbenderRetargetChoiceHandler(),
        DispersalBounceAndDiscardChoiceHandler(),
        ShaunAttackCopyChoiceHandler(),
        ShaunAttackCopyDestChoiceHandler(),
        MotherlodeEtbEnergyChoiceHandler(),
        MotherlodeAttackPayChoiceHandler(),
        MotherlodeReflexiveTargetChoiceHandler(),
        AdmiralBrassReanimateChoiceHandler(),
        SteamboatEtbExileChoiceHandler(),
        SteamboatAttackExileChoiceHandler(),
        InnocuousResearcherEndStepChoiceHandler(),
        RenegadeSilentEndStepChoiceHandler(),
        *P2_B2_02_CHOICE_HANDLERS,
        TaggerdyBattalionEntryChoiceHandler(),
        MissionBriefingChoiceHandler(),
        MobVerdictSecretCouncilChoiceHandler(),
        ClavilenoAttackChoiceHandler(),
        *P2_B2_09_CHOICE_HANDLERS,
        CurseOfFenricCh1ChoiceHandler(),
        CurseOfFenricCh2ChoiceHandler(),
        CurseOfFenricCh3ChoiceHandler(),
        DayOfTheDoctorCh4ChoiceHandler(),
        BillPottsCopyChoiceHandler(),
        ClaraPreGameColorChoiceHandler(),
        CharnelSerenadeReanimateChoiceHandler(),
        *P2_B2_10_CHOICE_HANDLERS,
        DoomsdayConfluenceChoiceHandler(),
        *P2_B2_18_CHOICE_HANDLERS,
        *P2_B2_34_CHOICE_HANDLERS,
        EnsnaredMaraVillainousChoiceHandler(),
        EnsnaredMaraCastChoiceHandler(),
        GreatIntelligenceVillainousChoiceHandler(),
        GreatIntelligenceDiscardChoiceHandler(),
        GreatIntelligenceHandCastChoiceHandler(),
        HuntedByTheFamilyChoiceHandler(),
        *P2_B2_25_CHOICE_HANDLERS,
        *P2_B2_27_CHOICE_HANDLERS,
        *P2_B2_21_CHOICE_HANDLERS,
        *P2_B2_28_CHOICE_HANDLERS,
        *P2_B2_30_CHOICE_HANDLERS,
        *P2_B2_26_CHOICE_HANDLERS,
        *P2_B2_31_CHOICE_HANDLERS,
        *P2_B2_32_CHOICE_HANDLERS,
        *P2_B2_35_CHOICE_HANDLERS,
        *P2_B2_37_CHOICE_HANDLERS,
        *P2_B2_43_CHOICE_HANDLERS,
        *P2_B2_22_CHOICE_HANDLERS,
        *P2_B2_49_CHOICE_HANDLERS,
        GallifreyUpkeepPutChoiceHandler(),
        *P2_B2_41_CHOICE_HANDLERS,
        *P2_B2_45_CHOICE_HANDLERS,
        *P2_B2_39_CHOICE_HANDLERS,
        *P2_B2_53_CHOICE_HANDLERS,
        *P2_B2_51_CHOICE_HANDLERS,
        *P2_B2_33_CHOICE_HANDLERS,
        *P2_B3_07_CHOICE_HANDLERS,
        *P2_B3_03_CHOICE_HANDLERS,
        *P2_B3_15_CHOICE_HANDLERS,
        *P2_B3_16_CHOICE_HANDLERS,
        *P2_B3_05_CHOICE_HANDLERS,
        *P2_B3_10_CHOICE_HANDLERS,
        *P2_B3_14_CHOICE_HANDLERS,
        *P2_B3_02_CHOICE_HANDLERS,
        *P2_B3_11_CHOICE_HANDLERS,
        *P2_B3_08_CHOICE_HANDLERS,
        *P2_B3_09_CHOICE_HANDLERS,
        *P2_B3_04_CHOICE_HANDLERS,
        *P2_B3_06_CHOICE_HANDLERS,
        *P2_B3_01_CHOICE_HANDLERS,
        *P2_B3_13_CHOICE_HANDLERS,
        *P2_B3_19_CHOICE_HANDLERS,
        *P2_B3_23_CHOICE_HANDLERS,
        *P2_B3_27_CHOICE_HANDLERS,
        *P2_B3_30_CHOICE_HANDLERS,
        *P2_B3_17_CHOICE_HANDLERS,
        *P2_B3_18_CHOICE_HANDLERS,
        *P2_B3_24_CHOICE_HANDLERS,
        *P2_B3_21_CHOICE_HANDLERS,
        *P2_B3_26_CHOICE_HANDLERS,
        *P2_B3_20_CHOICE_HANDLERS,
        *P2_B3_22_CHOICE_HANDLERS,
        *P2_B3_39_CHOICE_HANDLERS,
        *P2_B3_41_CHOICE_HANDLERS,
        *P2_B3_38_CHOICE_HANDLERS,
        *P2_B3_32_CHOICE_HANDLERS,
        *P2_B3_31_CHOICE_HANDLERS,
        *P2_B3_44_CHOICE_HANDLERS,
        *P2_B3_33_CHOICE_HANDLERS,
        *P2_B3_35_CHOICE_HANDLERS,
        *P2_B3_45_CHOICE_HANDLERS,
        *P2_B3_54_CHOICE_HANDLERS,
        *P2_B3_40_CHOICE_HANDLERS,
        *P2_B3_42_CHOICE_HANDLERS,
        *P2_B3_43_CHOICE_HANDLERS,
        *P2_B3_34_CHOICE_HANDLERS,
        *P2_B3_37_CHOICE_HANDLERS,
        *P2_B3_36_CHOICE_HANDLERS,
        *P2_B3_59_CHOICE_HANDLERS,
        *P2_B4_01_CHOICE_HANDLERS,
        *P2_B3_53_CHOICE_HANDLERS,
        *P2_B3_56_CHOICE_HANDLERS,
        *P2_B3_47_CHOICE_HANDLERS,
        *P2_B3_52_CHOICE_HANDLERS,
        *P2_B3_48_CHOICE_HANDLERS,
        *P2_B3_46_CHOICE_HANDLERS,
        *P2_B3_49_CHOICE_HANDLERS,
        *P2_B3_55_CHOICE_HANDLERS,
        *P2_B3_58_CHOICE_HANDLERS,
        *P2_B3_50_CHOICE_HANDLERS,
        *P2_B3_57_CHOICE_HANDLERS,
        *P2_B3_60_CHOICE_HANDLERS,
        *LIFE_OF_THE_PARTY_CHOICE_HANDLERS,
        *P2_B3_51_CHOICE_HANDLERS,
        *P2_B4_02_CHOICE_HANDLERS,
        *P2_B4_07_CHOICE_HANDLERS,
        *P2_B4_11_CHOICE_HANDLERS,
        *P2_B4_04_CHOICE_HANDLERS,
        *P2_B4_05_CHOICE_HANDLERS,
        *P2_B4_10_CHOICE_HANDLERS,
        *P2_B4_14_CHOICE_HANDLERS,
        *P2_B4_06_CHOICE_HANDLERS,
        *P2_B4_08_CHOICE_HANDLERS,
        *P2_B4_15_CHOICE_HANDLERS,
        *P2_B4_16_CHOICE_HANDLERS,
        *P2_B4_03_CHOICE_HANDLERS,
        *P2_B4_09_CHOICE_HANDLERS,
        *P2_B4_13_CHOICE_HANDLERS,
        *P2_B4_17_CHOICE_HANDLERS,
        *P2_B4_18_CHOICE_HANDLERS,
        *P2_B4_23_CHOICE_HANDLERS,
        *P2_B4_19_CHOICE_HANDLERS,
        *P2_B4_12_CHOICE_HANDLERS,
        *P2_B4_20_CHOICE_HANDLERS,
        *P2_B4_25_CHOICE_HANDLERS,
        *P2_B4_30_CHOICE_HANDLERS,
        *P2_B4_26_CHOICE_HANDLERS,
        *P2_B4_33_CHOICE_HANDLERS,
        *P2_B4_27_CHOICE_HANDLERS,
        *P2_B4_28_CHOICE_HANDLERS,
        *P2_B4_32_CHOICE_HANDLERS,
        *P2_B4_34_CHOICE_HANDLERS,
        *P2_B4_35_CHOICE_HANDLERS,
        *P2_B4_37_CHOICE_HANDLERS,
        *P2_B4_46_CHOICE_HANDLERS,
        *P2_B4_59_CHOICE_HANDLERS,
        *P2_B4_45_CHOICE_HANDLERS,
        *P2_B4_42_CHOICE_HANDLERS,
        *P2_B4_54_CHOICE_HANDLERS,
        *P2_B4_52_CHOICE_HANDLERS,
        *P2_B4_60_CHOICE_HANDLERS,
        *P2_B4_55_CHOICE_HANDLERS,
        *P2_B5_15_CHOICE_HANDLERS,
        *P2_B5_26_CHOICE_HANDLERS,
        *P2_B5_36_CHOICE_HANDLERS,
        *P2_B5_52_CHOICE_HANDLERS,
        *P2_B5_51_CHOICE_HANDLERS,
        *P2_B5_53_CHOICE_HANDLERS,
        *P2_B5_54_CHOICE_HANDLERS,
        *P2_B6_01_CHOICE_HANDLERS,
        *P2_B5_33_CHOICE_HANDLERS,
        *P2_B5_39_CHOICE_HANDLERS,
        *P2_B5_38_CHOICE_HANDLERS,
        *P2_B5_18_CHOICE_HANDLERS,
        *P2_B5_03_CHOICE_HANDLERS,
        *P2_B5_02_CHOICE_HANDLERS,
        *P2_B5_19_CHOICE_HANDLERS,
        *P2_B5_01_CHOICE_HANDLERS,
        *P2_B5_08_CHOICE_HANDLERS,
        *P2_B5_09_CHOICE_HANDLERS,
        *P2_B5_12_CHOICE_HANDLERS,
        *P2_B5_07_CHOICE_HANDLERS,
        *P2_B5_11_CHOICE_HANDLERS,
        *P2_B5_17_CHOICE_HANDLERS,
        *P2_B5_10_CHOICE_HANDLERS,
        *P2_B5_16_CHOICE_HANDLERS,
        *P2_B5_13_CHOICE_HANDLERS,
        *P2_B5_23_CHOICE_HANDLERS,
        *P2_B5_22_CHOICE_HANDLERS,
        *P2_B5_20_CHOICE_HANDLERS,
        *P2_B5_24_CHOICE_HANDLERS,
        *P2_B5_21_CHOICE_HANDLERS,
        *P2_B4_24_CHOICE_HANDLERS,
        *P2_B4_21_CHOICE_HANDLERS,
        *P2_B4_29_CHOICE_HANDLERS,
        *P2_B4_31_CHOICE_HANDLERS,
        *P2_B4_22_CHOICE_HANDLERS,
        *P2_B4_49_CHOICE_HANDLERS,
        *P2_B4_43_CHOICE_HANDLERS,
        *P2_B4_44_CHOICE_HANDLERS,
        *P2_B4_48_CHOICE_HANDLERS,
        *P2_B4_41_CHOICE_HANDLERS,
        *P2_B4_38_CHOICE_HANDLERS,
        *P2_B4_36_CHOICE_HANDLERS,
        *P2_B4_50_CHOICE_HANDLERS,
        *P2_B4_47_CHOICE_HANDLERS,
        *P2_B4_39_CHOICE_HANDLERS,
        *P2_B4_53_CHOICE_HANDLERS,
        *P2_B4_40_CHOICE_HANDLERS,
        *P2_B4_51_CHOICE_HANDLERS,
        *P2_B4_56_CHOICE_HANDLERS,
        *P2_B4_58_CHOICE_HANDLERS,
        *P2_B4_57_CHOICE_HANDLERS,
        *P2_B5_06_CHOICE_HANDLERS,
        *P2_B5_05_CHOICE_HANDLERS,
        *P2_B5_04_CHOICE_HANDLERS,
        *P2_B5_14_CHOICE_HANDLERS,
        *P2_B5_30_CHOICE_HANDLERS,
        *P2_B5_34_CHOICE_HANDLERS,
        *P2_B5_44_CHOICE_HANDLERS,
        *P2_B5_45_CHOICE_HANDLERS,
        *P2_B5_47_CHOICE_HANDLERS,
        *P2_B5_43_CHOICE_HANDLERS,
        *P2_B5_48_CHOICE_HANDLERS,
        *P2_B5_27_CHOICE_HANDLERS,
        *P2_B5_29_CHOICE_HANDLERS,
        *P2_B5_25_CHOICE_HANDLERS,
        *P2_B5_32_CHOICE_HANDLERS,
        *P2_B5_35_CHOICE_HANDLERS,
        *P2_B5_31_CHOICE_HANDLERS,
        *P2_B5_57_CHOICE_HANDLERS,
        *P2_B5_41_CHOICE_HANDLERS,
        *P2_B5_40_CHOICE_HANDLERS,
        *P2_B5_42_CHOICE_HANDLERS,
        *P2_B5_50_CHOICE_HANDLERS,
        *P2_B5_49_CHOICE_HANDLERS,
        *P2_B5_28_CHOICE_HANDLERS,
        *P2_B5_37_CHOICE_HANDLERS,
        *P2_B5_46_CHOICE_HANDLERS,
        *P2_B5_58_CHOICE_HANDLERS,
        *P2_B5_55_CHOICE_HANDLERS,
        *P2_B5_56_CHOICE_HANDLERS,
        *P2_B5_60_CHOICE_HANDLERS,
        *P2_B5_59_CHOICE_HANDLERS,
        *P2_B6_02_CHOICE_HANDLERS,
        *P2_B6_03_CHOICE_HANDLERS,
        *P2_B6_04_CHOICE_HANDLERS,
        *P2_B6_05_CHOICE_HANDLERS,
        *P2_B6_06_CHOICE_HANDLERS,
        *P2_B6_08_CHOICE_HANDLERS,
        *P2_B6_09_CHOICE_HANDLERS,
        *P2_B6_10_CHOICE_HANDLERS,
        *P2_B6_07_CHOICE_HANDLERS,
        *P2_B6_11_CHOICE_HANDLERS,
        *P2_B6_12_CHOICE_HANDLERS,
        *P2_B6_13_CHOICE_HANDLERS,
        *P2_B6_14_CHOICE_HANDLERS,
        *P2_B6_15_CHOICE_HANDLERS,
        *P2_B6_16_CHOICE_HANDLERS,
        *P2_B6_17_CHOICE_HANDLERS,
        *P2_B6_18_CHOICE_HANDLERS,
        *P2_B6_19_CHOICE_HANDLERS,
        *P2_B6_21_CHOICE_HANDLERS,
        *P2_B6_22_CHOICE_HANDLERS,
        *P2_B6_23_CHOICE_HANDLERS,
        *P2_B6_24_CHOICE_HANDLERS,
        *P2_B6_25_CHOICE_HANDLERS,
        *P2_B6_26_CHOICE_HANDLERS,
        *P2_B6_27_CHOICE_HANDLERS,
        *P2_B6_30_CHOICE_HANDLERS,
        *P2_B6_20_CHOICE_HANDLERS,
        *P2_B6_28_CHOICE_HANDLERS,
        *P2_B6_29_CHOICE_HANDLERS,
        *P2_B6_31_CHOICE_HANDLERS,
        *P2_B6_32_CHOICE_HANDLERS,
        *P2_B6_33_CHOICE_HANDLERS,
        *P2_B6_34_CHOICE_HANDLERS,
        *P2_B6_35_CHOICE_HANDLERS,
        *P2_B6_36_CHOICE_HANDLERS,
        *P2_B6_37_CHOICE_HANDLERS,
        *P2_B6_39_CHOICE_HANDLERS,
        *P2_B6_40_CHOICE_HANDLERS,
        *P2_B6_41_CHOICE_HANDLERS,
        *P2_B6_38_CHOICE_HANDLERS,
        *P2_B6_42_CHOICE_HANDLERS,
        *P2_B6_43_CHOICE_HANDLERS,
        *P2_B6_44_CHOICE_HANDLERS,
        *P2_B6_45_CHOICE_HANDLERS,
        *P2_B6_46_CHOICE_HANDLERS,
        *P2_B6_47_CHOICE_HANDLERS,
        *P2_B6_48_CHOICE_HANDLERS,
        *P2_B6_49_CHOICE_HANDLERS,
        *P2_B6_50_CHOICE_HANDLERS,
        *P2_B6_51_CHOICE_HANDLERS,
        *P2_B6_52_CHOICE_HANDLERS,
        *P2_B6_53_CHOICE_HANDLERS,
        *P2_B6_54_CHOICE_HANDLERS,
        *P2_B6_55_CHOICE_HANDLERS,
        *P2_B6_57_CHOICE_HANDLERS,
        *P2_B6_58_CHOICE_HANDLERS,
        *P2_B6_60_CHOICE_HANDLERS,
        *P2_B6_56_CHOICE_HANDLERS,
        *P2_B6_59_CHOICE_HANDLERS,
        *P2_B7_01_CHOICE_HANDLERS,
        *P2_B7_02_CHOICE_HANDLERS,
        *P2_B7_03_CHOICE_HANDLERS,
        *P2_B7_04_CHOICE_HANDLERS,
        *P2_B7_05_CHOICE_HANDLERS,
        *P2_B7_06_CHOICE_HANDLERS,
        *P2_B7_07_CHOICE_HANDLERS,
        *P2_B7_08_CHOICE_HANDLERS,
        *P2_B7_09_CHOICE_HANDLERS,
        *P2_B7_10_CHOICE_HANDLERS,
        *P2_B7_11_CHOICE_HANDLERS,
        *P2_B7_12_CHOICE_HANDLERS,
        *P2_B7_13_CHOICE_HANDLERS,
        *P2_B7_14_CHOICE_HANDLERS,
        *P2_B7_17_CHOICE_HANDLERS,
        *P2_B7_18_CHOICE_HANDLERS,
        *P2_B7_24_CHOICE_HANDLERS,
        *P2_B7_15_CHOICE_HANDLERS,
        *P2_B7_16_CHOICE_HANDLERS,
        *P2_B7_19_CHOICE_HANDLERS,
        *P2_B7_20_CHOICE_HANDLERS,
        *P2_B7_21_CHOICE_HANDLERS,
        *P2_B7_22_CHOICE_HANDLERS,
        *P2_B7_23_CHOICE_HANDLERS,
        *P2_B7_25_CHOICE_HANDLERS,
        *P2_B7_26_CHOICE_HANDLERS,
        *P2_B7_29_CHOICE_HANDLERS,
        *P2_B7_30_CHOICE_HANDLERS,
        *P2_B7_27_CHOICE_HANDLERS,
        *P2_B7_28_CHOICE_HANDLERS,
        *P2_B7_31_CHOICE_HANDLERS,
        *P2_B7_32_CHOICE_HANDLERS,
        *P2_B7_33_CHOICE_HANDLERS,
        *P2_B7_34_CHOICE_HANDLERS,
        *P2_B7_35_CHOICE_HANDLERS,
        *P2_B7_36_CHOICE_HANDLERS,
        *P2_B7_38_CHOICE_HANDLERS,
        *P2_B7_39_CHOICE_HANDLERS,
        *P2_B7_40_CHOICE_HANDLERS,
        *P2_B7_41_CHOICE_HANDLERS,
        *P2_B7_42_CHOICE_HANDLERS,
        *P2_B7_37_CHOICE_HANDLERS,
        *SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS,
        *CLUE_END_STEP_AND_EXILE_BURN_CHOICE_HANDLERS,
        *MASS_SACRIFICE_AND_SPELL_REGROWTH_CHOICE_HANDLERS,
        *BLOCK_BURN_AND_ESCALATE_CHOICE_HANDLERS,
        *BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS,
        *ESCALATE_STAT_MODIFIER_CHOICE_HANDLERS,
        *ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_CHOICE_HANDLERS,
        *DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS,
        *GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS,
        *UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS,
        *DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS,
        *GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_CHOICE_HANDLERS,
        *DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS,
        *CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_HANDLERS,
        *END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS,
        *WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS,
        *ROAR_OF_RESISTANCE_CHOICE_HANDLERS,
        *NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_HANDLERS,
        *MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS,
        *NO_REGEN_BURN_AND_UNBLOCKED_DRAW_CHOICE_HANDLERS,
        *FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS,
        *MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS,
        *ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS,
        *NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_CHOICE_HANDLERS,
        *UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_CHOICE_HANDLERS,
        *NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_CHOICE_HANDLERS,
        *SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS,
        BloodScrivenerChoiceHandler(),
        RescueFromTheUnderworldChoiceHandler(),
        *ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_CHOICE_HANDLERS,
        *COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS,
        *POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS,
        *GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS,
        *PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS,
        *UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_CHOICE_HANDLERS,
        *PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS,
        *OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS,
        *SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS,
        *CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS,
        *UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS,
        *CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS,
        *TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS,
        *DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS,
        *GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS,
        *REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS,
        *LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS,
        *UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS,
        *EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS,
        *NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS,
        *NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS,
        *SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS,
        *COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS,
        *EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS,
        *extension_choice_handlers(),
    )
