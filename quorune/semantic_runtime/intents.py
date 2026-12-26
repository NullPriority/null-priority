from __future__ import annotations

from ..rules.time_travel import TimeTravelIntent
from ..rules.departing_x_reflexive import PaidDepartureDamageIntent

from ..rules.name_stickers import NameStickerPlacementIntent
from ..bounded_hand_cast_model import ResolveBoundedHandCastIntent
from ..continuous_effect_model import ContinuousObjectIdentity
from ..chosen_counter_removal_model import RemoveCounterBatchIntent
from ..counter_removal import FateCleanup
from ..counter_removal import LoyaltyRemovalForImpulseIntent, RemoveAllCountersIntent
from ..rules.saga_lore_reward import SagaLoreRewardIntent
from ..resolving_cast_budget_model import ResolveBudgetedCastIntent
from ..stack_spell_copy_model import PermanentSpellCopySpec

from ..city_blessing_model import AscendIntent
from ..counter_placement_sets import validate_counter_set_recipient_authority
from ..announced_counter_allocation import validate_bound_counter_shares
from ..cipher_model import EncodeCipherIntent
from .card_designation_intent import SetCardDesignationIntent
from .soulbond_intent import PairSoulbondIntent
from .earthbend_intents import EarthbendIntent, FinishEarthbendIntent, ReturnEarthbentObjectsIntent
from ..permanent_designations import HarnessIntent
from ..suspect_model import SuspectIntent
from ..preparation_model import PrepareSourceIntent
from ..attack_reselection import ReselectAttackIntent
from ..combat_removal import CombatRemovalIntent
from ..whole_hand_discard_model import DiscardWholeHandsIntent
from ..discard_result_model import DiscardWholeHandsResultIntent
from ..hand_library_redraw_model import HandLibraryRedrawIntent
from ..drawing.captured_hand import RevealCapturedDrawsIntent, ResolveCapturedDrawCastIntent
from ..dungeon_progress import VentureProgressIntent
from ..initiative_model import TakeInitiativeIntent
from ..random_discard import RandomDiscardIntent
from ..rules.graveyard_card_targets import GraveyardReturnScope
from ..rules.random_graveyard_returns import RandomGraveyardReturnIntent
from .graveyard_recycling import GraveyardRecyclingIntent
from .random_hand_look import LookRandomHandCardIntent
from .announced_unblockable_power import AnnouncedUnblockablePower2Intent
from .damage_and_controller_draw_x import DamageTargetAndControllerDrawXIntent
from .turn_graveyard_loss import ScheduleTurnGraveyardLossIntent
from .goad_draw_mana import GoadDrawAddRedIntent
from .permanent_goad_control import PermanentGoadControlIntent
from .roll_d4_treasure_pass_right import RollD4TreasuresPassRightIntent
from .target_become_prepared import TargetBecomePreparedIntent
from .multi_zone_artifact_copy import MultiZoneArtifactCopyIntent
from .ghost_vacuum import ExileGraveyardCardForGhostVacuumIntent, ReturnGhostVacuumCreaturesIntent
from .mass_sacrifice_reanimate_prior import MassSacrificeReanimatePriorIntent
from .graveyard_adventure import GrantGraveyardAdventureIntent
from ..target_land_type_model import TargetLandTypeSettingIntent
from ..source_sacrifice_model import FixedSourceSacrificeIntent
from ..temporary_cast_rule_model import TemporaryCastRestrictionIntent
from ..draw_redirect_model import TemporaryDrawRedirectIntent
from ..target_combat_damage_multiplier_model import TargetCombatDamageMultiplierIntent
from ..next_draw_replacement_model import ScheduleNextDrawResultIntent
from ..game_hand_size_model import NoMaximumForGameIntent
from ..protected_attack_payment_model import TemporaryProtectedAttackPaymentIntent
from ..next_turn_attack_restriction_model import NextTurnAttackRestrictionIntent
from ..counter_bound_attack_model import CounterBoundAttackRestrictionIntent
from ..extra_combat_model import ScheduleExtraCombatIntent
from ..additional_beginning_model import ScheduleAdditionalBeginningIntent
from ..additional_end_step_model import ScheduleAdditionalEndStepIntent
from ..rules.main_phase_combat_model import UntapTurnAttackersIntent
from ..rules.token_mill_repeat import TokenMillRepeatIntent
from ..turn_skip_model import ScheduleTurnSkipIntent
from ..next_player_untap_model import ProhibitNextPlayerUntapIntent
from ..library_search_model import ProhibitLibrarySearchIntent
from .control_intents import ControlIntent
from .domain_intent import DomainEffectIntent
from .entry_enchantment_return_intent import EntryEnchantmentReturnIntent
from .zone_move_intent import (
    MillCardsIntent, ZoneMoveIntent, ExilePublicGraveyardCardIntent, MovePublicZoneSetIntent,
    MoveObjectsSimultaneouslyIntent, _freeze_replacement_selections,
)
from .counter_movement_intent import CounterMovementIntent
from .connive_intent import ConniveCompletedIntent
from .ring_intent import BeginRingTemptationIntent, CompleteRingBearerIntent
from .creation_intents import (
    CreateCompiledEmblemIntent, CreateRegenerationShieldIntent, CreateRegenerationShieldSetIntent,
)
from .champion_intent import ChampionExileIntent, ReturnLinkedAbilityExileIntent
from .energy_payment import PayEnergyIntent
from ..reflexive_trigger_model import QueueReflexiveTriggerIntent, QueueRevealUntilReflexiveIntent
from ..source_untap_rule_model import PendingSourceUntapRestraint

from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, TYPE_CHECKING, TypeAlias

from ..ordered_incarnation_exclusion import OrderedIncarnationExclusion
from ..affected_permanents import AffectedPermanentSetSpec
from ..rules.destruction_result_model import DestructionFollowup
from ..rules.artifact_destruction_treasure import ArtifactDestructionTreasure
from ..rules.destroyed_creature_toughness_life import DestroyedCreatureToughnessLife
from ..rules.destroy_nonbasic_land_damage import DestroyNonbasicLandDamage
from ..rules.destroy_other_died_draw import DestroyOtherDiedDraw
from ..rules.destroy_subtype_toughness_life import DestroySubtypeToughnessLife
from ..rules.destroyed_creature_copy import DestroyedCreatureCopy
from ..rules.nonbasic_land_source_untap import NonbasicLandSourceUntap
from ..rules.target_controller_library_reveal import TargetControllerLibraryReveal
from ..rules.announced_destruction_controller_tokens import AnnouncedDestructionControllerTokens
from ..rules.controlled_destruction_source_counters import ControlledDestructionSourceCounters
from ..rules.revealed_library_top import RevealedLibraryTopSpec
from ..public_zone_moves import PublicZoneMoveSetSpec
from ..drawing.model import DrawCardsIntent
from ..native_rules import native
from ..announced_damage import AllocatedDamageRecipient
from ..fixed_damage_set_model import FixedDamageSetSpec, dealt_life_gain_group_is_closed
from ..damage_death_exile_model import DamageDeathExileScope
from ..fractional_quantity_model import HalfQuantitySpec
from ..impulse_access_model import (
    ImpulseAccessDuration, impulse_access_request_count_is_legal, impulse_access_play_policy_is_legal,
)
from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.library_scry import ScryArrangement
from .library_arrangement_intent_validation import validate_scry_intent, validate_surveil_intent
from .library_selection_intent import LibrarySelectionIntent
from ..rules.ripple_resolution_model import ResolveRippleCastIntent,RippleBottomIntent
from ..rules.library_surveillance import SurveilArrangement
from ..rules.hand_inspection import InspectHandIntent
from .colored_hand_reveal import RevealColoredHandCardsIntent
from ..zone_trigger_events import ZoneTransitionKind
from .composition_intent import CompositionIntent,ResumeCompositionOrderIntent
from .context import SemanticSourceContext

if TYPE_CHECKING:
    from ..triggered_token_movement_model import TriggeredTokenMovementCause
    from ..stack_counter import CounterActivationProhibition
from .madness_intent import MadnessChoiceIntent
from .miracle_intent import MiracleCastChoiceIntent
from ..discover_model import DiscoverCastIntent,DiscoverCleanupIntent
from ..fixed_top_exile import ResolvingExileLandPlayIntent
from ..rules.shared_type_library_play_model import ResolvingSharedTypeLibraryPlayIntent
from ..rules.qualified_library_cast import ResolveQualifiedLibraryCastIntent
from ..rules.named_card_copy import CreateNamedCardCopyIntent, SettleNamedCardCopyIntent
from ..targeted_graveyard_cast_model import GraveyardCastIntent
from ..rules.graveyard_copy_cast_model import ExileGraveyardCopiesIntent
from ..rules.linked_exile_copy_cast import CommitLinkedCopySet


_EXPLORE_LABEL = "Explore"
_REASON_FIELD = "reason"

from .token_creation_intent import CreateTokenIntent, DistributedTokenCreationIntent
from .permanent_and_zone_intents import (
    ImpulseAccessIntent,
    BecomeMonarchIntent,
    SetPermanentTappedIntent,
    ProhibitNextUntapIntent,
    SetPermanentsTappedIntent,
    UntapAllCreaturesIntent,
    DestroyPermanentIntent,
    DestroyPermanentSetIntent,
    DestroyPermanentTargetsIntent,
    ReturnPermanentToOwnerHandIntent,
    ReturnGraveyardCardToOwnerHandIntent,
    ExilePermanentIntent,
    DealFixedDamageSetIntent,
)
from .player_and_library_intents import (
    AddManaIntent,
    BecomeMonstrousIntent,
    BecomeRenownedIntent,
    RecordChoiceIntent,
    ExploreCompletedIntent,
    ChooseOneRestBottomRandomIntent,
    ShuffleLibraryIntent,
    ReturnCardsToLibraryTopIntent,
    RecordZoneMoveIntent,
    LifeChangeIntent,
    PayLifeIntent,
    RevealLibraryCardsIntent,
    RevealEachLibraryTopIntent,
    MoveLibraryCardsToBottomIntent,
    ScryLibraryIntent,
    SurveilLibraryIntent,
    ReorderLibraryTopIntent,
    PayManaCostIntent,
)
from .counter_and_stack_intents import (
    PlaceCountersIntent,
    RemoveCountersIntent,
    CounterPlacementAmount,
    PlaceCounterBatchIntent,
    PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent,
    CounterStackIntent,
    EliminatePlayersIntent,
    SimultaneousResultIntent,
    WinGameIntent,
    CopyStackItemIntent,
    RetargetStackItemIntent,
    CopyControlledTokensIntent,
    AddSubtypeIntent,
    GrantZoneObjectKeywordIntent,
    ProliferateSubject,
    ProliferateIntent,
    FlipSourcePermanentIntent,
)


SemanticIntent: TypeAlias = (
    FlipSourcePermanentIntent |
    DrawCardsIntent | ControlIntent
    | QueueReflexiveTriggerIntent
    | QueueRevealUntilReflexiveIntent
    | MillCardsIntent
    | BecomeMonarchIntent
    | VentureProgressIntent
    | TakeInitiativeIntent
    | SetPermanentTappedIntent
    | ProhibitNextUntapIntent
    | ProhibitNextPlayerUntapIntent
    | SetPermanentsTappedIntent
    | UntapAllCreaturesIntent
    | CreateRegenerationShieldIntent
    | CreateRegenerationShieldSetIntent
    | DestroyPermanentIntent
    | CompositionIntent
    | DestroyPermanentSetIntent
    | DestroyPermanentTargetsIntent
    | ReturnPermanentToOwnerHandIntent
    | ReturnGraveyardCardToOwnerHandIntent
    | ExilePermanentIntent
    | ExilePublicGraveyardCardIntent
    | MovePublicZoneSetIntent
    | DealFixedDamageSetIntent
    | AddManaIntent
    | PaidDepartureDamageIntent
    | NameStickerPlacementIntent
    | SetCardDesignationIntent
    | BecomeMonstrousIntent
    | BecomeRenownedIntent
    | PrepareSourceIntent
    | PairSoulbondIntent
    | RecordChoiceIntent
    | ConniveCompletedIntent
    | BeginRingTemptationIntent
    | CreateCompiledEmblemIntent
    | CompleteRingBearerIntent
    | ChampionExileIntent
    | EncodeCipherIntent
    | ReturnLinkedAbilityExileIntent
    | ZoneMoveIntent
    | MoveObjectsSimultaneouslyIntent
    | MadnessChoiceIntent
    | MiracleCastChoiceIntent
    | DiscoverCastIntent
    | ResolvingExileLandPlayIntent
    | ResolvingSharedTypeLibraryPlayIntent
    | ResolveQualifiedLibraryCastIntent
    | CreateNamedCardCopyIntent
    | SettleNamedCardCopyIntent
    | RevealCapturedDrawsIntent
    | ResolveCapturedDrawCastIntent
    | ResolveBoundedHandCastIntent
    | ResolveBudgetedCastIntent
    | ResolveRippleCastIntent
    | RippleBottomIntent
    | GraveyardCastIntent
    | ExileGraveyardCopiesIntent
    | CommitLinkedCopySet
    | DiscoverCleanupIntent
    | ChooseOneRestBottomRandomIntent
    | ShuffleLibraryIntent
    | ReturnCardsToLibraryTopIntent
    | RecordZoneMoveIntent
    | LifeChangeIntent
    | PayLifeIntent
    | PayEnergyIntent
    | RevealLibraryCardsIntent
    | RevealEachLibraryTopIntent
    | InspectHandIntent
    | RevealColoredHandCardsIntent
    | MoveLibraryCardsToBottomIntent
    | ScryLibraryIntent
    | SurveilLibraryIntent
    | LibrarySelectionIntent
    | ReorderLibraryTopIntent
    | PayManaCostIntent
    | PlaceCountersIntent
    | RemoveCountersIntent
    | RemoveCounterBatchIntent
    | LoyaltyRemovalForImpulseIntent
    | SagaLoreRewardIntent
    | CounterMovementIntent
    | FateCleanup
    | RemoveAllCountersIntent
    | PlaceCounterBatchIntent
    | PlaceCountersOnSetIntent
    | PlaceCountersOnTargetsIntent
    | PlacePlayerCountersIntent
    | CounterStackIntent
    | EliminatePlayersIntent
    | WinGameIntent
    | CopyStackItemIntent
    | RetargetStackItemIntent
    | CreateTokenIntent
    | DistributedTokenCreationIntent
    | CopyControlledTokensIntent
    | AddSubtypeIntent
    | GrantZoneObjectKeywordIntent
    | TimeTravelIntent
    | ProliferateIntent
    | DomainEffectIntent
    | DiscardWholeHandsIntent
    | DiscardWholeHandsResultIntent
    | HandLibraryRedrawIntent
    | RandomDiscardIntent
    | RandomGraveyardReturnIntent
    | GraveyardRecyclingIntent
    | LookRandomHandCardIntent
    | AnnouncedUnblockablePower2Intent
    | DamageTargetAndControllerDrawXIntent
    | ScheduleTurnGraveyardLossIntent
    | GoadDrawAddRedIntent
    | PermanentGoadControlIntent
    | RollD4TreasuresPassRightIntent
    | TargetBecomePreparedIntent
    | MultiZoneArtifactCopyIntent
    | ExileGraveyardCardForGhostVacuumIntent
    | ReturnGhostVacuumCreaturesIntent
    | MassSacrificeReanimatePriorIntent
    | GrantGraveyardAdventureIntent
    | TargetLandTypeSettingIntent
    | FixedSourceSacrificeIntent
    | TemporaryCastRestrictionIntent | TemporaryDrawRedirectIntent | TargetCombatDamageMultiplierIntent | ScheduleNextDrawResultIntent | NoMaximumForGameIntent
    | TemporaryProtectedAttackPaymentIntent
    | NextTurnAttackRestrictionIntent | CounterBoundAttackRestrictionIntent
    | ScheduleTurnSkipIntent
    | ScheduleExtraCombatIntent
    | ScheduleAdditionalBeginningIntent
    | ScheduleAdditionalEndStepIntent
    | UntapTurnAttackersIntent
    | TokenMillRepeatIntent
    | EarthbendIntent
    | FinishEarthbendIntent
    | ReturnEarthbentObjectsIntent
    | SuspectIntent
    | HarnessIntent
    | ReselectAttackIntent
    | CombatRemovalIntent
    | ProhibitLibrarySearchIntent
    | AscendIntent
)
ResultShape: TypeAlias = Literal["single", "by_player"]


@dataclass(frozen=True, slots=True)
class IntentPlan:
    operation: str
    handler_id: str
    intents: tuple[SemanticIntent, ...]
    result_shape: ResultShape = "single"

    def __post_init__(self) -> None:
        if self.result_shape not in {"single", "by_player"}:
            raise ValueError(f"Unknown intent result shape {self.result_shape!r}")
        if self.result_shape == "single" and len(self.intents) != 1:
            raise ValueError("A single-result plan must contain one intent")


# Top-level assignments preserve static AST exports for capability resolution.
from .counter_and_stack_intents import (
    CopyControlledTokensIntent as _cap_export_CopyControlledTokensIntent,
    CounterStackIntent as _cap_export_CounterStackIntent,
    PlaceCounterBatchIntent as _cap_export_PlaceCounterBatchIntent,
    PlaceCountersIntent as _cap_export_PlaceCountersIntent,
    PlaceCountersOnSetIntent as _cap_export_PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent as _cap_export_PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent as _cap_export_PlacePlayerCountersIntent,
    ProliferateIntent as _cap_export_ProliferateIntent,
    ProliferateSubject as _cap_export_ProliferateSubject,
    RemoveCountersIntent as _cap_export_RemoveCountersIntent,
)
from .permanent_and_zone_intents import (
    DealFixedDamageSetIntent as _cap_export_DealFixedDamageSetIntent,
    ImpulseAccessIntent as _cap_export_ImpulseAccessIntent,
    ReturnGraveyardCardToOwnerHandIntent as _cap_export_ReturnGraveyardCardToOwnerHandIntent,
)
from .player_and_library_intents import (
    BecomeMonstrousIntent as _cap_export_BecomeMonstrousIntent,
    BecomeRenownedIntent as _cap_export_BecomeRenownedIntent,
    ExploreCompletedIntent as _cap_export_ExploreCompletedIntent,
    PayLifeIntent as _cap_export_PayLifeIntent,
    PayManaCostIntent as _cap_export_PayManaCostIntent,
    ScryLibraryIntent as _cap_export_ScryLibraryIntent,
    SurveilLibraryIntent as _cap_export_SurveilLibraryIntent,
)
BecomeMonstrousIntent = _cap_export_BecomeMonstrousIntent
BecomeRenownedIntent = _cap_export_BecomeRenownedIntent
CopyControlledTokensIntent = _cap_export_CopyControlledTokensIntent
CounterStackIntent = _cap_export_CounterStackIntent
DealFixedDamageSetIntent = _cap_export_DealFixedDamageSetIntent
ExploreCompletedIntent = _cap_export_ExploreCompletedIntent
ImpulseAccessIntent = _cap_export_ImpulseAccessIntent
PayLifeIntent = _cap_export_PayLifeIntent
PayManaCostIntent = _cap_export_PayManaCostIntent
PlaceCounterBatchIntent = _cap_export_PlaceCounterBatchIntent
PlaceCountersIntent = _cap_export_PlaceCountersIntent
PlaceCountersOnSetIntent = _cap_export_PlaceCountersOnSetIntent
PlaceCountersOnTargetsIntent = _cap_export_PlaceCountersOnTargetsIntent
PlacePlayerCountersIntent = _cap_export_PlacePlayerCountersIntent
ProliferateIntent = _cap_export_ProliferateIntent
ProliferateSubject = _cap_export_ProliferateSubject
RemoveCountersIntent = _cap_export_RemoveCountersIntent
ReturnGraveyardCardToOwnerHandIntent = _cap_export_ReturnGraveyardCardToOwnerHandIntent
ScryLibraryIntent = _cap_export_ScryLibraryIntent
SurveilLibraryIntent = _cap_export_SurveilLibraryIntent

