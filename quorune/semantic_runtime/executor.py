from __future__ import annotations

from hashlib import sha256
from inspect import getsource
from ..native_rules import native as _quorune_rules_native

from ..rules.time_travel import TimeTravelIntent
from ..rules.departing_x_reflexive import PaidDepartureDamageIntent, queue_paid_damage

from ..rules.name_stickers import NameStickerPlacementIntent, commit_placement
from ..rules.opponent_blight import OpponentBlightBatchIntent
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from .counter_removal_handlers import execute_counter_removal
from ..rules.nonbasic_land_source_untap import NonbasicLandSourceUntap
from ..rules.target_controller_library_reveal import (
    TargetControllerLibraryReveal, committed_target_controller_library_result, target_controller_library_facts,
)
from ..bounded_hand_cast_model import ResolveBoundedHandCastIntent
from ..resolving_cast_budget_model import ResolveBudgetedCastIntent
from ..rules.ripple_resolution_model import ResolveRippleCastIntent,RippleBottomIntent
from .composition_intent import ResumeCompositionOrderIntent
from .graveyard_card_result_intent import GraveyardCardCounterLifeIntent
from .graveyard_exile_branch_intent import GraveyardExileBranchIntent
from .graveyard_exile_token_intent import GraveyardExileTokenIntent
from .graveyard_exile_type_outcome_intent import GraveyardExileTypeOutcomeIntent
from .mutate_intent import SelectMutateMergeIntent
from ..city_blessing_model import AscendIntent
from ..cipher_model import EncodeCipherIntent
from .soulbond_intent import PairSoulbondIntent
from ..discover_model import DiscoverCastIntent,DiscoverCleanupIntent
from ..fixed_top_exile import ResolvingExileLandPlayIntent
from ..rules.shared_type_library_play_model import ResolvingSharedTypeLibraryPlayIntent
from ..rules.qualified_library_cast import ResolveQualifiedLibraryCastIntent
from ..rules.named_card_copy import CreateNamedCardCopyIntent, SettleNamedCardCopyIntent
from ..rules.loot_spell_discard_life import LootSpellDiscardIntent
from ..rules.optional_hand_plot import OptionalHandPlotIntent
from ..rules.saga_treasure_sacrifice import SagaTreasureSacrificeIntent
from ..drawing.captured_hand import RevealCapturedDrawsIntent, ResolveCapturedDrawCastIntent
from ..dungeon_progress import VentureProgressIntent
from ..initiative_model import TakeInitiativeIntent
from ..targeted_graveyard_cast_model import GraveyardCastIntent
from ..rules.discarded_card_cast import DiscardedCardCastIntent
from ..rules.sphinx_attack_mill_cast import SphinxMillCastIntent
from ..rules.first_cast_reveal import FirstRevealCastIntent
from ..rules.ward_waterbend import WardWaterbendPaymentIntent
from ..rules.narset_discard_reflexive import NarsetDiscardIntent
from ..rules.ultimatum_search import UltimatumSearchExileIntent, UltimatumCastIntent
from ..rules.graveyard_copy_cast_model import ExileGraveyardCopiesIntent
from ..rules.linked_exile_copy_cast import CommitLinkedCopySet, execute_linked_copy_set
from .life_batch_intent import LifeLossBatchIntent
from .life_gain_cost_intent import LifeGainCostBatchIntent
from .counter_movement_intent import COUNTER_MOVEMENT_INTENT_TYPES
from .exploit_intent import ExploitSacrificeIntent
from .life_execution import LIFE_INTENT_TYPES,execute_life_intent
from .control_intents import (
    DirectionalControlIntent,
    GainControlIntent, GainControlSetIntent, GainSpellControlIntent,
    ExchangePermanentControlIntent, GiveControlIntent, GiveControlSetIntent, RestoreOwnerControlIntent,
)
from ..whole_hand_discard_model import DiscardWholeHandsIntent
from ..discard_result_model import DiscardWholeHandsResultIntent
from ..hand_library_redraw_model import HandLibraryRedrawIntent
from ..rules.hand_or_top_reveal import RevealSelectedHandCardIntent
from .colored_hand_reveal import RevealColoredHandCardsIntent
from ..rules.discard_results import execute_discard_result
from .whole_hand_discard import execute_whole_hand_discard
from ..random_discard import RandomDiscardIntent
from .random_discard import execute_random_discard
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
from .random_graveyard_returns import execute_random_graveyard_return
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
from ..rules.token_mill_repeat import TokenMillRepeatIntent, execute_token_mill_repeat
from ..rules.library_bottom_results import LibraryBottomResultIntent, commit_library_bottom_creature_result
from ..turn_skip_model import ScheduleTurnSkipIntent
from .intents import FlipSourcePermanentIntent
from ..next_player_untap_model import ProhibitNextPlayerUntapIntent
from .earthbend_intents import EarthbendIntent, FinishEarthbendIntent, ReturnEarthbentObjectsIntent
from ..permanent_designations import HarnessIntent
from ..suspect_model import SuspectIntent
from ..preparation_model import PrepareSourceIntent
from ..attack_reselection import ReselectAttackIntent, commit_reselection
from ..combat_removal import CombatRemovalIntent, execute_combat_removal
from ..rules.temporary_cast_restrictions import apply_temporary_cast_restriction
from ..library_search_model import ProhibitLibrarySearchIntent
from ..rules.library_search_rules import apply_library_search_prohibition
from .stack_execution import STACK_INTENT_TYPES, execute_stack_intent
from .creation_execution import CREATION_INTENT_TYPES,execute_creation_intent
from .champion_execution import CHAMPION_INTENT_TYPES, execute_champion_intent

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from .. import (
    destruction,
    permanent_exile,
    public_zone_moves,
    regeneration,
    return_to_hand,
    tap_state,
)
from ..destruction import DestructionHost
from ..permanent_exile import PermanentExileHost
from ..regeneration import RegenerationHost
from ..return_to_hand import ReturnToHandHost
from ..tap_state import TapStateHost
from ..unearth import resolve_unearth_intent, UnearthIntent
from ..combat_entry_activations import (
    EncoreTokensIntent,
    NinjutsuEntryIntent,
    resolve_encore_tokens,
    resolve_ninjutsu_entry,
)
from ..self_zone_move import resolve_self_zone_move, SelfZoneMoveIntent
from ..counter_removal import FateCleanup
from ..counter_removal import AllPermanentCountersThenTokenExileIntent, LoyaltyRemovalForImpulseIntent, RemoveAllOpponentCountersIntent
from ..rules.saga_lore_reward import SagaLoreRewardIntent
from ..public_tap_state_sets import (
    PublicTapStateSetError,
    SetPublicPermanentsTappedIntent,
    resolve_public_tap_state_set,
)
from .context import SemanticNodeError
from .stack_effect_binding import (
    _bind_event_resolution_results,
    _finalize_stack_resolution_effect,
    _optional_result_scope,
)
from .stack_instruction_preparation import prepare_source_bound_resolution
from .intents import (
    AddManaIntent,
    AddSubtypeIntent,
    BecomeMonstrousIntent,
    BecomeRenownedIntent,
    BecomeMonarchIntent,
    CounterStackIntent,
    ChooseOneRestBottomRandomIntent,
    CopyControlledTokensIntent,
    CopyStackItemIntent,
    CreateTokenIntent,
    ChampionExileIntent,
    ReturnLinkedAbilityExileIntent,
    CreateRegenerationShieldIntent,
    CreateRegenerationShieldSetIntent,
    DealFixedDamageSetIntent,
    DomainEffectIntent,
    DestroyPermanentIntent,
    DestroyPermanentSetIntent,
    DestroyPermanentTargetsIntent,
    DrawCardsIntent,
    IntentPlan,
    EliminatePlayersIntent,
    WinGameIntent,
    ExploreCompletedIntent,
    ConniveCompletedIntent,
    ExilePermanentIntent,
    ExilePublicGraveyardCardIntent,
    GrantZoneObjectKeywordIntent,
    LifeChangeIntent,
    LibrarySelectionIntent,
    MoveObjectsSimultaneouslyIntent,
    MadnessChoiceIntent,
    MiracleCastChoiceIntent,
    MovePublicZoneSetIntent,
    MoveLibraryCardsToBottomIntent,
    MillCardsIntent,
    ImpulseAccessIntent,
    InspectHandIntent,
    ScryLibraryIntent,
    SurveilLibraryIntent,
    PayManaCostIntent,
    PayLifeIntent,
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
    RevealEachLibraryTopIntent,
    SetCardDesignationIntent,
    SetPermanentTappedIntent,
    ProhibitNextUntapIntent,
    SetPermanentsTappedIntent,
    ShuffleLibraryIntent,
    UntapAllCreaturesIntent,
    ZoneMoveIntent,
    ProliferateIntent,
)


class SemanticIntentSink(
    TapStateHost,
    DestructionHost,
    PermanentExileHost,
    ReturnToHandHost,
    RegenerationHost,
    Protocol,
):
    turn_steps: Any

    def apply_domain_effect_intent(self, intent: DomainEffectIntent) -> Any: ...

    def draw(
        self,
        seat: str,
        count: int = 1,
        *,
        reason: str = "draw",
        private: bool = False,
    ) -> list[str]: ...

    def become_monarch(self, seat: str, *, reason: str) -> str: ...

    def apply_mana_intent(self, intent: AddManaIntent) -> int: ...

    def set_card_designation_intent(
        self,
        intent: SetCardDesignationIntent,
    ) -> str: ...

    def become_monstrous_intent(
        self,
        intent: BecomeMonstrousIntent,
    ) -> object: ...

    def become_renowned_intent(
        self,
        intent: BecomeRenownedIntent,
    ) -> object: ...

    def record_choice_intent(self, intent: RecordChoiceIntent) -> None: ...

    def complete_explore_intent(
        self,
        intent: ExploreCompletedIntent,
    ) -> None: ...

    def complete_connive_intent(self, intent: ConniveCompletedIntent) -> None: ...

    def move_object_intent(self, intent: ZoneMoveIntent) -> str: ...
    def exploit_sacrifice_intent(self,intent: ExploitSacrificeIntent) -> str: ...

    def move_objects_simultaneously_intent(
        self,
        intent: MoveObjectsSimultaneouslyIntent,
        *,
        prepared_composition: Any = None,
    ) -> tuple[str, ...] | CommittedQuantityFollowup | int: ...

    def madness_choice_intent(self, intent: MadnessChoiceIntent) -> None: ...

    def choose_one_rest_bottom_random_intent(
        self,
        intent: ChooseOneRestBottomRandomIntent,
    ) -> tuple[str, ...]: ...

    def shuffle_library_intent(self, intent: ShuffleLibraryIntent) -> None: ...

    def return_cards_to_library_top_intent(
        self,
        intent: ReturnCardsToLibraryTopIntent,
    ) -> tuple[str, ...]: ...

    def record_zone_move_intent(self, intent: RecordZoneMoveIntent) -> None: ...

    def apply_life_change_intent(self, intent: LifeChangeIntent) -> int: ...
    def apply_life_gain_cost_batch_intent(self, intent: LifeGainCostBatchIntent) -> int: ...

    def apply_life_loss_batch_intent(self, intent: LifeLossBatchIntent) -> int: ...

    def pay_life_intent(self, intent: PayLifeIntent) -> int: ...

    def reveal_library_cards_intent(
        self,
        intent: RevealLibraryCardsIntent,
    ) -> tuple[str, ...]: ...

    def reveal_each_library_top_intent(self, intent: RevealEachLibraryTopIntent) -> object: ...

    def inspect_hand_intent(
        self,
        intent: InspectHandIntent,
    ) -> tuple[str, ...]: ...

    def reveal_colored_hand_cards_intent(self, intent: RevealColoredHandCardsIntent) -> tuple[str, ...]: ...

    def reveal_selected_hand_card_intent(self, intent: RevealSelectedHandCardIntent) -> str: ...

    def move_library_cards_to_bottom_intent(
        self,
        intent: MoveLibraryCardsToBottomIntent,
    ) -> tuple[str, ...]: ...

    def scry_library_intent(
        self,
        intent: ScryLibraryIntent,
    ) -> tuple[str, ...]: ...

    def surveil_library_intent(
        self,
        intent: SurveilLibraryIntent,
    ) -> object: ...

    def library_selection_intent(
        self,
        intent: LibrarySelectionIntent,
    ) -> tuple[str, ...] | CommittedQuantityFollowup: ...

    def reorder_library_top_intent(
        self,
        intent: ReorderLibraryTopIntent,
    ) -> tuple[str, ...]: ...

    def pay_mana_cost_intent(self, intent: PayManaCostIntent) -> None: ...

    def gain_control_intent(self, intent: GainControlIntent | GiveControlIntent | GainSpellControlIntent) -> object: ...

    def gain_control_set_intent(self, intent: GainControlSetIntent | GiveControlSetIntent | RestoreOwnerControlIntent
                                | ExchangePermanentControlIntent | DirectionalControlIntent) -> object: ...

    def place_counters_intent(
        self,
        intent: PlaceCountersIntent,
    ) -> tuple[str, ...]: ...

    def place_opponent_blight_batch_intent(self, intent: OpponentBlightBatchIntent) -> tuple[str, ...]: ...

    def place_counter_batch_intent(
        self,
        intent: PlaceCounterBatchIntent,
    ) -> tuple[str, ...]: ...

    def place_counters_on_set_intent(
        self,
        intent: PlaceCountersOnSetIntent,
    ) -> tuple[str, ...]: ...

    def place_counters_on_targets_intent(
        self,
        intent: PlaceCountersOnTargetsIntent,
    ) -> tuple[str, ...]: ...

    def place_player_counters_intent(
        self,
        intent: PlacePlayerCountersIntent,
    ) -> tuple[str, ...]: ...

    def remove_counters_intent(
        self,
        intent: RemoveCountersIntent,
    ) -> Any: ...

    def remove_counter_batch_intent(self, intent: RemoveCounterBatchIntent) -> Any: ...

    def remove_loyalty_for_impulse_intent(self, intent: LoyaltyRemovalForImpulseIntent) -> Any: ...
    def commit_saga_lore_reward_intent(self, intent: SagaLoreRewardIntent) -> Any: ...

    def remove_all_counters_intent(
        self,
        intent: RemoveAllCountersIntent | AllPermanentCountersThenTokenExileIntent | RemoveAllOpponentCountersIntent | FateCleanup,
    ) -> Any: ...

    def counter_stack_intent(self, intent: CounterStackIntent) -> None: ...

    def player_outcome_intent(self, intent: EliminatePlayersIntent | WinGameIntent) -> None: ...

    def copy_stack_item_intent(self, intent: CopyStackItemIntent) -> str | None: ...

    def retarget_stack_item_intent(
        self,
        intent: RetargetStackItemIntent,
    ) -> str: ...

    def create_token_intent(self, intent: CreateTokenIntent) -> tuple[str, ...]: ...

    def copy_controlled_tokens_intent(
        self,
        intent: CopyControlledTokensIntent,
    ) -> tuple[str, ...]: ...

    def add_subtype_intent(self, intent: AddSubtypeIntent) -> str: ...

    def grant_zone_object_keyword_intent(
        self,
        intent: GrantZoneObjectKeywordIntent,
    ) -> str | tuple[str, ...]: ...

    def time_travel_intent(self, intent: TimeTravelIntent) -> None: ...
    def proliferate_intent(self, intent: ProliferateIntent) -> CommittedQuantityFollowup | None: ...

    def deal_fixed_damage_set_intent(
        self,
        intent: DealFixedDamageSetIntent,
    ) -> Any: ...

    def destroy_permanent_set_intent(
        self,
        intent: DestroyPermanentSetIntent,
    ) -> Any: ...

    def move_public_zone_set_intent(
        self,
        intent: MovePublicZoneSetIntent,
    ) -> Any: ...

@dataclass(frozen=True, slots=True)
class DrawResolutionBatch:
    """Draw intents that must use the replacement-aware resolution path."""

    intents: tuple[DrawCardsIntent, ...]


@dataclass(frozen=True, slots=True)
class DrawResolutionRequest:
    current: DrawCardsIntent | None
    remaining_effects: tuple[dict[str, Any], ...]


def draw_resolution_batch(plan: IntentPlan) -> DrawResolutionBatch | None:
    if not all(isinstance(intent, DrawCardsIntent) for intent in plan.intents):
        return None
    return DrawResolutionBatch(
        intents=tuple(
            intent
            for intent in plan.intents
            if isinstance(intent, DrawCardsIntent)
        )
    )


def draw_intent_effect(intent: DrawCardsIntent) -> dict[str, Any]:
    """Serialize a queued typed draw without reintroducing untyped defaults."""

    effect = {
        "op": (
            "draw_with_actions"
            if intent.post_draw_actions
            else "draw"
        ),
        "player": intent.player,
        "count": intent.count,
        "private": intent.private,
        "reason": intent.reason,
    }
    if intent.post_draw_actions:
        effect["post_draw_actions"] = [
            action.to_dict() for action in intent.post_draw_actions
        ]
    return effect


def prepare_draw_resolution(
    plan: IntentPlan,
    following_effects: tuple[Mapping[str, Any], ...],
) -> DrawResolutionRequest | None:
    batch = draw_resolution_batch(plan)
    if batch is None:
        return None
    current = batch.intents[0] if batch.intents else None
    return DrawResolutionRequest(
        current=current,
        remaining_effects=(
            *(
                draw_intent_effect(intent)
                for intent in batch.intents[1:]
            ),
            *(dict(effect) for effect in following_effects),
        ),
    )


PermanentObjectIntent = (
    SelectMutateMergeIntent |
    ResumeCompositionOrderIntent |
    PairSoulbondIntent | GainControlIntent | GainSpellControlIntent | GainControlSetIntent | GiveControlIntent | GiveControlSetIntent | RestoreOwnerControlIntent | ExchangePermanentControlIntent | DirectionalControlIntent | CreateRegenerationShieldIntent
    | CreateRegenerationShieldSetIntent
    | ChampionExileIntent | ReturnLinkedAbilityExileIntent
    | EncodeCipherIntent
    | PrepareSourceIntent
    | DestroyPermanentIntent
    | DestroyPermanentSetIntent
    | DestroyPermanentTargetsIntent
    | ExilePermanentIntent
    | ExilePublicGraveyardCardIntent
    | ReselectAttackIntent
    | CombatRemovalIntent
    | MovePublicZoneSetIntent
    | ReturnPermanentToOwnerHandIntent
    | ReturnGraveyardCardToOwnerHandIntent
)
PERMANENT_OBJECT_INTENT_TYPES = (
    SelectMutateMergeIntent,
    ResumeCompositionOrderIntent,
    EncodeCipherIntent,
    PrepareSourceIntent,
    *CHAMPION_INTENT_TYPES,
    PairSoulbondIntent,
    GainControlIntent, GainSpellControlIntent, GainControlSetIntent, GiveControlIntent, GiveControlSetIntent, DirectionalControlIntent,
    RestoreOwnerControlIntent, ExchangePermanentControlIntent,
    CreateRegenerationShieldIntent,
    CreateRegenerationShieldSetIntent,
    DestroyPermanentIntent,
    DestroyPermanentSetIntent,
    DestroyPermanentTargetsIntent,
    ExilePermanentIntent,
    ExilePublicGraveyardCardIntent,
    ReselectAttackIntent,
    CombatRemovalIntent,
    MovePublicZoneSetIntent,
    ReturnPermanentToOwnerHandIntent,
    ReturnGraveyardCardToOwnerHandIntent,
)


def _destroy_permanent_with_result(sink, intent):
    from ..object_query import exact_numeric_characteristic
    from ..rules.destroyed_creature_copy import DestroyedCreatureCopy, commit_destroyed_creature_copy
    from ..rules.destroyed_creature_toughness_life import DestroyedCreatureToughnessLife
    from ..rules.destroy_nonbasic_land_damage import DestroyNonbasicLandDamage
    from ..rules.destroy_other_died_draw import DestroyOtherDiedDraw, any_creature_died_before_destruction
    from ..rules.destroy_subtype_toughness_life import DestroySubtypeToughnessLife

    if isinstance(intent.followup, DestroyedCreatureCopy):
        return commit_destroyed_creature_copy(sink, intent)
    target = sink._resolve_object(intent.actor, intent.object_ref, zones={"battlefield"})
    original = None
    if isinstance(intent.followup, TargetControllerLibraryReveal):
        original = (target.object_id, target.logical_object_id, target_controller_library_facts(sink, target))
    land_controller = target.controller
    other_creature_died = (
        any_creature_died_before_destruction(sink, actor=intent.actor)
        if isinstance(intent.followup, DestroyOtherDiedDraw)
        else False
    )
    effective = sink._effective_card_data(target)
    types, subtypes, supertypes = sink._type_parts(str(effective.get("type_line") or ""))
    if isinstance(intent.followup, (DestroyedCreatureToughnessLife, DestroySubtypeToughnessLife)):
        toughness = exact_numeric_characteristic(target, effective, "toughness") or 0
    result = destruction.destroy_permanent_refs(
        sink, (intent.object_ref,), actor=intent.actor, reason=intent.reason,
        replacement_selections=intent.replacement_selections,
    )
    if original is not None:
        object_id, identity, facts = original
        return committed_target_controller_library_result(sink, target_ref=intent.object_ref,
            target_object_id=object_id, target_identity=identity, caster=intent.actor, before=facts)
    if isinstance(intent.followup, NonbasicLandSourceUntap):
        return intent.followup.committed_result(target_was_basic="basic" in supertypes)
    if isinstance(intent.followup, DestroyNonbasicLandDamage):
        return intent.followup.committed_result(
            nonbasic="basic" not in supertypes,
            controller=land_controller,
        )
    if isinstance(intent.followup, DestroyOtherDiedDraw):
        return intent.followup.committed_result(other_creature_died=other_creature_died)
    if isinstance(intent.followup, DestroySubtypeToughnessLife):
        return intent.followup.committed_result(
            matched=intent.followup.matches_subtypes(subtypes),
            toughness=toughness,
        )
    destroyed = target.object_id in result.destroyed_object_ids
    if isinstance(intent.followup, DestroyedCreatureToughnessLife):
        return intent.followup.committed_result(destroyed=destroyed, toughness=toughness)
    return intent.followup.committed_result(artifact="artifact" in types, destroyed=destroyed)


def _destroy_target_set_with_followup(sink, intent):
    from ..rules.controlled_destruction_source_counters import (
        ControlledDestructionSourceCounters, commit_controlled_destruction_source_counters,
    )

    if isinstance(intent.followup, ControlledDestructionSourceCounters):
        return commit_controlled_destruction_source_counters(sink, intent)
    originals = tuple(sink._resolve_object(intent.actor, ref, zones={"battlefield"}) for ref in intent.object_refs)
    controllers = {card.object_id: card.controller for card in originals}
    result = destruction.destroy_permanent_refs(
        sink, intent.object_refs, actor=intent.actor, reason=intent.reason,
        replacement_selections=intent.replacement_selections,
        record_graveyard_outcomes=intent.followup.requires_graveyard,
    )
    committed = result.died_object_ids if intent.followup.requires_graveyard else result.destroyed_object_ids
    if intent.followup.uses_targeted_controllers:
        return intent.followup.from_committed_controllers(card.controller for card in originals)
    return intent.followup.from_committed_controllers(
        controllers[object_id] for object_id in committed if object_id in controllers
    )


def _execute_permanent_object_intent(
    sink: SemanticIntentSink,
    intent: PermanentObjectIntent,
) -> tuple[str, object]:
    if isinstance(intent, PrepareSourceIntent):
        from ..preparation import resolve_prepare_source

        return "preparation", resolve_prepare_source(sink, intent)
    if isinstance(intent, ReselectAttackIntent):
        return intent.attacker_id, commit_reselection(sink, intent)
    if isinstance(intent, CombatRemovalIntent):
        return intent.object_ref, execute_combat_removal(sink, intent)
    if isinstance(intent,SelectMutateMergeIntent):
        from ..rules.mutate_resolution import commit_mutate_merge
        return intent.actor,commit_mutate_merge(sink,intent)
    if isinstance(intent,ResumeCompositionOrderIntent):
        from ..composition_ordering import resume_composition_order
        return intent.actor,resume_composition_order(sink,intent)
    if isinstance(intent, EncodeCipherIntent):
        from ..rules.cipher import encode_cipher
        return 'cipher', encode_cipher(sink, intent)
    if isinstance(intent, CHAMPION_INTENT_TYPES):
        return execute_champion_intent(sink, intent)
    if isinstance(intent, PairSoulbondIntent):
        from ..soulbond_state import commit_soulbond_pair
        pair = commit_soulbond_pair(sink, pair_id=intent.pair_id,
            source_ref=intent.source_ref, partner_ref=intent.partner_ref, controller=intent.actor,
            source_identity=intent.source_identity, partner_identity=intent.partner_identity,
            entered_ref=intent.entered_ref, entered_identity=intent.entered_identity)
        return 'pair', pair.pair_id
    if isinstance(intent, (GainControlIntent, GiveControlIntent, GainSpellControlIntent)):
        return intent.object_ref, sink.gain_control_intent(intent)
    if isinstance(intent, (GainControlSetIntent, GiveControlSetIntent, RestoreOwnerControlIntent,
                           ExchangePermanentControlIntent, DirectionalControlIntent)):
        return intent.actor, sink.gain_control_set_intent(intent)
    if isinstance(intent, CreateRegenerationShieldSetIntent):
        return intent.actor, tuple(_execute_permanent_object_intent(sink, shield)[1] for shield in intent.shields)
    if isinstance(intent, CreateRegenerationShieldIntent):
        return (
            intent.object_ref,
            regeneration.create_regeneration_shield(
                sink,
                intent.object_ref,
                actor=intent.actor,
                reason=intent.reason,
                logical_object_id=intent.logical_object_id,
            ),
        )
    if isinstance(intent, DestroyPermanentIntent):
        if intent.followup is not None:
            return intent.object_ref, _destroy_permanent_with_result(sink, intent)
        return (
            intent.object_ref,
            destruction.destroy_permanent_refs(
                sink,
                (intent.object_ref,),
                actor=intent.actor,
                reason=intent.reason,
                regeneration_prohibited=intent.regeneration_prohibited,
                replacement_selections=intent.replacement_selections,
            ),
        )
    if isinstance(intent, DestroyPermanentSetIntent):
        return intent.actor, sink.destroy_permanent_set_intent(intent)
    if isinstance(intent, DestroyPermanentTargetsIntent):
        if intent.followup is not None:
            return intent.actor, _destroy_target_set_with_followup(sink, intent)
        return (
            intent.actor,
            destruction.destroy_permanent_refs(
                sink,
                intent.object_refs,
                actor=intent.actor,
                reason=intent.reason,
                regeneration_prohibited=intent.regeneration_prohibited,
                replacement_selections=intent.replacement_selections,
            ),
        )
    from ..rules.exile_distributed_copy import ExileDistributedCopyIntent, commit_exile_distributed_copy
    if isinstance(intent, ExileDistributedCopyIntent):
        return intent.object_ref, commit_exile_distributed_copy(sink, intent)
    from ..rules.exile_unless_subtype_life import ExileUnlessSubtypeLifeIntent, commit_exile_unless_subtype_life
    if isinstance(intent, ExileUnlessSubtypeLifeIntent):
        return intent.object_ref, commit_exile_unless_subtype_life(sink, intent)
    if isinstance(intent, ExilePermanentIntent):
        from .linked_exile_activations import SelfLinkedPermanentExileIntent

        if isinstance(intent, SelfLinkedPermanentExileIntent):
            from ..linked_ability_exile_state import exile_permanent_for_linked_activation

            return intent.object_ref, exile_permanent_for_linked_activation(sink, intent)
        return (
            intent.object_ref,
            permanent_exile.exile_permanent(
                sink,
                intent.object_ref,
                actor=intent.actor,
                reason=intent.reason,
                replacement_selections=intent.replacement_selections,
                triggered_movement_cause=intent.triggered_movement_cause,
            ),
        )
    return _execute_public_zone_intent(sink, intent)


def _execute_public_zone_intent(sink: SemanticIntentSink, intent) -> tuple[str, object]:
    if isinstance(intent, GraveyardCardCounterLifeIntent):
        from ..rules.graveyard_card_results import commit_graveyard_card_counter_life
        return intent.object_ref, commit_graveyard_card_counter_life(sink, intent)
    if isinstance(intent, GraveyardExileBranchIntent):
        from ..rules.graveyard_exile_branches import commit_graveyard_exile_branch

        return intent.object_ref, commit_graveyard_exile_branch(sink, intent)
    if isinstance(intent, GraveyardExileTokenIntent):
        from ..rules.graveyard_exile_tokens import commit_graveyard_exile_token

        return intent.object_ref, commit_graveyard_exile_token(sink, intent)
    if isinstance(intent, GraveyardExileTypeOutcomeIntent):
        from ..rules.graveyard_exile_type_outcomes import commit_graveyard_exile_type_outcomes

        return intent.object_ref, commit_graveyard_exile_type_outcomes(sink, intent)
    if isinstance(intent, ExilePublicGraveyardCardIntent):
        if intent.linked_source is not None:
            from ..linked_ability_exile_state import exile_graveyard_card_for_linked_ability
            return intent.object_ref, exile_graveyard_card_for_linked_ability(
                sink, object_ref=intent.object_ref, source=intent.linked_source, ability_pair=intent.linked_pair,
                actor=intent.actor, reason=intent.reason, replacement_selections=intent.replacement_selections,
            )
        return (
            intent.object_ref,
            public_zone_moves.exile_public_graveyard_card(
                sink,
                intent.object_ref,
                actor=intent.actor,
                reason=intent.reason,
                replacement_selections=intent.replacement_selections,
            ),
        )
    if isinstance(intent, MovePublicZoneSetIntent):
        return intent.actor, sink.move_public_zone_set_intent(intent)
    if isinstance(intent, ReturnPermanentToOwnerHandIntent):
        result = return_to_hand.return_permanent_to_owner_hand(
            sink, intent.object_ref, actor=intent.actor, reason=intent.reason,
            replacement_selections=intent.replacement_selections,
        )
        if intent.offer_plains_search:
            from ..rules.combat_return_search import continuation
            return intent.object_ref, continuation(intent.actor)
        if intent.draw_if_previously_controlled:
            from ..rules.return_controlled_draw import committed_return_draw

            return intent.object_ref, committed_return_draw(result, actor=intent.actor)
        return intent.object_ref, result
    from ..rules.graveyard_return_subtype_draw import (
        ReturnGraveyardCardSubtypeDrawIntent,
        commit_graveyard_return_subtype_draw,
    )
    if isinstance(intent, ReturnGraveyardCardSubtypeDrawIntent):
        return intent.object_ref, commit_graveyard_return_subtype_draw(sink, intent)
    return (
        intent.object_ref,
        return_to_hand.return_graveyard_card_to_owner_hand(
            sink,
            intent.object_ref,
            actor=intent.actor,
            reason=intent.reason,
            replacement_selections=intent.replacement_selections,
            target_snapshot=intent.target_snapshot,
            scope=intent.scope,
        ),
    )


RecordingIntent = (
    RecordChoiceIntent | ExploreCompletedIntent | ConniveCompletedIntent | InspectHandIntent
    | RevealColoredHandCardsIntent | RevealSelectedHandCardIntent
)
RECORDING_INTENT_TYPES = (
    RecordChoiceIntent,
    ExploreCompletedIntent,
    ConniveCompletedIntent,
    InspectHandIntent,
    RevealColoredHandCardsIntent,
    RevealSelectedHandCardIntent,
)


def _execute_recording_intent(
    sink: SemanticIntentSink,
    intent: RecordingIntent,
) -> tuple[str, None]:
    if isinstance(intent, RecordChoiceIntent):
        sink.record_choice_intent(intent)
        return intent.actor, None
    if isinstance(intent, InspectHandIntent):
        return intent.player, sink.inspect_hand_intent(intent)
    if isinstance(intent, RevealSelectedHandCardIntent):
        return intent.actor, sink.reveal_selected_hand_card_intent(intent)
    if isinstance(intent,RevealColoredHandCardsIntent):
        return intent.actor,sink.reveal_colored_hand_cards_intent(intent)
    if isinstance(intent, ConniveCompletedIntent):
        sink.complete_connive_intent(intent)
        return intent.conniver.ref, None
    sink.complete_explore_intent(intent)
    return intent.explorer_ref, None


LibraryIntent = (
    ChooseOneRestBottomRandomIntent
    | ShuffleLibraryIntent
    | ReturnCardsToLibraryTopIntent
    | RevealLibraryCardsIntent
    | RevealEachLibraryTopIntent
    | MoveLibraryCardsToBottomIntent
    | ScryLibraryIntent
    | SurveilLibraryIntent
    | LibrarySelectionIntent
    | ReorderLibraryTopIntent
)
LIBRARY_INTENT_TYPES = (
    ChooseOneRestBottomRandomIntent,
    ShuffleLibraryIntent,
    ReturnCardsToLibraryTopIntent,
    RevealLibraryCardsIntent,
    RevealEachLibraryTopIntent,
    MoveLibraryCardsToBottomIntent,
    ScryLibraryIntent,
    SurveilLibraryIntent,
    LibrarySelectionIntent,
    ReorderLibraryTopIntent,
)


def _execute_library_intent(
    sink: SemanticIntentSink,
    intent: LibraryIntent,
) -> tuple[str, object]:
    if isinstance(intent, ChooseOneRestBottomRandomIntent):
        return intent.player, sink.choose_one_rest_bottom_random_intent(intent)
    if isinstance(intent, ShuffleLibraryIntent):
        sink.shuffle_library_intent(intent)
        return intent.player, None
    if isinstance(intent, ReturnCardsToLibraryTopIntent):
        return intent.player, sink.return_cards_to_library_top_intent(intent)
    if isinstance(intent, RevealLibraryCardsIntent):
        return intent.player, sink.reveal_library_cards_intent(intent)
    if isinstance(intent, RevealEachLibraryTopIntent):
        return intent.actor, sink.reveal_each_library_top_intent(intent)
    if isinstance(intent, MoveLibraryCardsToBottomIntent):
        return intent.player, sink.move_library_cards_to_bottom_intent(intent)
    if isinstance(intent, ScryLibraryIntent):
        return intent.player, sink.scry_library_intent(intent)
    if isinstance(intent, SurveilLibraryIntent):
        return intent.player, sink.surveil_library_intent(intent)
    if isinstance(intent, LibrarySelectionIntent):
        return intent.player, sink.library_selection_intent(intent)
    return intent.player, sink.reorder_library_top_intent(intent)


# The generated dispatcher calls this group for single and batch counter
# instructions. Keep the concrete sink and result key specific to each intent.
CounterPlacementIntent = (
    FateCleanup
    | TimeTravelIntent
    | OpponentBlightBatchIntent
    | PlaceCounterBatchIntent
    | PlaceCountersIntent
    | PlaceCountersOnSetIntent
    | PlaceCountersOnTargetsIntent
    | PlacePlayerCountersIntent
)
COUNTER_PLACEMENT_INTENT_TYPES = (
    FateCleanup,
    TimeTravelIntent,
    OpponentBlightBatchIntent,
    PlaceCounterBatchIntent,
    PlaceCountersIntent,
    PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent,
)
_COUNTER_RESULT_KEY = "counters"


def _execute_counter_placement_intent(
    sink: SemanticIntentSink,
    intent: CounterPlacementIntent,
) -> tuple[str, object]:
    if isinstance(intent, FateCleanup):
        return _COUNTER_RESULT_KEY, sink.remove_all_counters_intent(intent)
    if isinstance(intent, TimeTravelIntent):
        return intent.actor, sink.time_travel_intent(intent)
    if isinstance(intent, OpponentBlightBatchIntent):
        return _COUNTER_RESULT_KEY, sink.place_opponent_blight_batch_intent(intent)
    if isinstance(intent, PlaceCounterBatchIntent):
        return _COUNTER_RESULT_KEY, sink.place_counter_batch_intent(intent)
    if isinstance(intent, PlaceCountersIntent):
        from .source_counter_reflexive_intent import PlaceSourceCounterReflexiveIntent

        if isinstance(intent, PlaceSourceCounterReflexiveIntent):
            from ..rules.source_counter_reflexive import commit_source_counter_reflexive

            return _COUNTER_RESULT_KEY, commit_source_counter_reflexive(sink, intent)
        return _COUNTER_RESULT_KEY, sink.place_counters_intent(intent)
    if isinstance(intent, PlaceCountersOnSetIntent):
        return _COUNTER_RESULT_KEY, sink.place_counters_on_set_intent(intent)
    if isinstance(intent, PlaceCountersOnTargetsIntent):
        return _COUNTER_RESULT_KEY, sink.place_counters_on_targets_intent(intent)
    return "player_counters", sink.place_player_counters_intent(intent)


PlayerIntent = (
    BecomeMonarchIntent | MillCardsIntent | ImpulseAccessIntent | DiscardWholeHandsIntent
    | DiscardWholeHandsResultIntent | HandLibraryRedrawIntent | RandomDiscardIntent | RandomGraveyardReturnIntent
    | GraveyardRecyclingIntent | LookRandomHandCardIntent | AnnouncedUnblockablePower2Intent
    | DamageTargetAndControllerDrawXIntent | ScheduleTurnGraveyardLossIntent
    | GoadDrawAddRedIntent | PermanentGoadControlIntent | RollD4TreasuresPassRightIntent | TargetBecomePreparedIntent
    | MultiZoneArtifactCopyIntent | ExileGraveyardCardForGhostVacuumIntent | ReturnGhostVacuumCreaturesIntent
    | MassSacrificeReanimatePriorIntent | GrantGraveyardAdventureIntent | FixedSourceSacrificeIntent
    | TemporaryCastRestrictionIntent | TemporaryDrawRedirectIntent | TargetCombatDamageMultiplierIntent | ScheduleNextDrawResultIntent | ProhibitLibrarySearchIntent | ScheduleTurnSkipIntent | ScheduleExtraCombatIntent
    | ScheduleAdditionalBeginningIntent | ScheduleAdditionalEndStepIntent | NoMaximumForGameIntent
    | TemporaryProtectedAttackPaymentIntent
    | NextTurnAttackRestrictionIntent | CounterBoundAttackRestrictionIntent
    | EarthbendIntent | FinishEarthbendIntent | ReturnEarthbentObjectsIntent | SuspectIntent | HarnessIntent | TokenMillRepeatIntent | LibraryBottomResultIntent
    | VentureProgressIntent | TakeInitiativeIntent
)
PLAYER_INTENT_TYPES = (
    BecomeMonarchIntent, MillCardsIntent, ImpulseAccessIntent, DiscardWholeHandsIntent,
    DiscardWholeHandsResultIntent, HandLibraryRedrawIntent, RandomDiscardIntent, RandomGraveyardReturnIntent,
    GraveyardRecyclingIntent, LookRandomHandCardIntent, AnnouncedUnblockablePower2Intent,
    DamageTargetAndControllerDrawXIntent, ScheduleTurnGraveyardLossIntent,
    GoadDrawAddRedIntent, PermanentGoadControlIntent, RollD4TreasuresPassRightIntent, TargetBecomePreparedIntent,
    MultiZoneArtifactCopyIntent, ExileGraveyardCardForGhostVacuumIntent, ReturnGhostVacuumCreaturesIntent,
    MassSacrificeReanimatePriorIntent,
    GrantGraveyardAdventureIntent,
    TargetLandTypeSettingIntent, FixedSourceSacrificeIntent,
    TemporaryCastRestrictionIntent, TemporaryDrawRedirectIntent, TargetCombatDamageMultiplierIntent, ScheduleNextDrawResultIntent, ProhibitLibrarySearchIntent, ScheduleTurnSkipIntent, ScheduleExtraCombatIntent, ScheduleAdditionalBeginningIntent, ScheduleAdditionalEndStepIntent, NoMaximumForGameIntent,
    TemporaryProtectedAttackPaymentIntent,
    NextTurnAttackRestrictionIntent, CounterBoundAttackRestrictionIntent,
    EarthbendIntent, FinishEarthbendIntent, ReturnEarthbentObjectsIntent, SuspectIntent, HarnessIntent, TokenMillRepeatIntent, LibraryBottomResultIntent,
    VentureProgressIntent, TakeInitiativeIntent,
)
TapStateIntent = (
    SetPermanentTappedIntent
    | ProhibitNextUntapIntent
    | tap_state.ProhibitAttackingCreaturesNextUntapIntent
    | ProhibitNextPlayerUntapIntent
    | SetPermanentsTappedIntent
    | SetPublicPermanentsTappedIntent
    | UntapTurnAttackersIntent
)
TAP_STATE_INTENT_TYPES = (
    SetPermanentTappedIntent,
    ProhibitNextUntapIntent,
    tap_state.ProhibitAttackingCreaturesNextUntapIntent,
    ProhibitNextPlayerUntapIntent,
    SetPermanentsTappedIntent,
    SetPublicPermanentsTappedIntent,
    UntapTurnAttackersIntent,
)


def _execute_player_intent(
    sink: SemanticIntentSink,
    intent: PlayerIntent,
) -> tuple[str, object]:
    if isinstance(intent, FixedSourceSacrificeIntent):
        from .source_sacrifice import apply_fixed_source_sacrifice
        return intent.actor, apply_fixed_source_sacrifice(sink, intent)
    if isinstance(intent, TargetLandTypeSettingIntent):
        from ..rules.target_land_type import apply_target_land_type
        return intent.actor, apply_target_land_type(sink, intent)
    if isinstance(intent, GraveyardRecyclingIntent):
        from ..rules.graveyard_recycling import execute_graveyard_recycling
        return intent.actor, execute_graveyard_recycling(sink, intent)
    if isinstance(intent, LookRandomHandCardIntent):
        from .random_hand_look import execute_look_random_hand_card
        return intent.actor, execute_look_random_hand_card(sink, intent)
    if isinstance(intent, AnnouncedUnblockablePower2Intent):
        from .announced_unblockable_power import execute_announced_unblockable_power2
        return intent.actor, execute_announced_unblockable_power2(sink, intent)
    if isinstance(intent, DamageTargetAndControllerDrawXIntent):
        from .damage_and_controller_draw_x import execute_damage_and_draw_x
        return intent.actor, execute_damage_and_draw_x(sink, intent)
    if isinstance(intent, ScheduleTurnGraveyardLossIntent):
        from .turn_graveyard_loss import execute_schedule_turn_graveyard_loss
        return intent.actor, execute_schedule_turn_graveyard_loss(sink, intent)
    if isinstance(intent, GoadDrawAddRedIntent):
        from .goad_draw_mana import execute_goad_draw_add_red
        return intent.actor, execute_goad_draw_add_red(sink, intent)
    if isinstance(intent, PermanentGoadControlIntent):
        from .permanent_goad_control import execute_permanent_goad_control
        return intent.actor, execute_permanent_goad_control(sink, intent)
    if isinstance(intent, RollD4TreasuresPassRightIntent):
        from .roll_d4_treasure_pass_right import execute_roll_d4_treasures_pass_right
        return intent.actor, execute_roll_d4_treasures_pass_right(sink, intent)
    if isinstance(intent, TargetBecomePreparedIntent):
        from .target_become_prepared import execute_target_become_prepared
        return intent.actor, execute_target_become_prepared(sink, intent)
    if isinstance(intent, MultiZoneArtifactCopyIntent):
        from .multi_zone_artifact_copy import execute_multi_zone_artifact_copy
        return intent.actor, execute_multi_zone_artifact_copy(sink, intent)
    if isinstance(intent, ExileGraveyardCardForGhostVacuumIntent):
        from .ghost_vacuum import execute_ghost_vacuum_exile
        return intent.actor, execute_ghost_vacuum_exile(sink, intent)
    if isinstance(intent, ReturnGhostVacuumCreaturesIntent):
        from .ghost_vacuum import execute_ghost_vacuum_return
        return intent.actor, execute_ghost_vacuum_return(sink, intent)
    if isinstance(intent, MassSacrificeReanimatePriorIntent):
        from .mass_sacrifice_reanimate_prior import execute_mass_sac_reanimate_prior
        return intent.actor, execute_mass_sac_reanimate_prior(sink, intent)
    if isinstance(intent, GrantGraveyardAdventureIntent):
        from .graveyard_adventure import execute_grant_graveyard_adventure
        return intent.actor, execute_grant_graveyard_adventure(sink, intent)
    if isinstance(intent, TakeInitiativeIntent):
        from ..initiative_runtime import commit_take_initiative

        return intent.player, commit_take_initiative(sink, intent)
    if isinstance(intent, VentureProgressIntent):
        from ..dungeon_runtime import commit_venture_progress

        return intent.offer.owner, commit_venture_progress(sink, intent)
    if isinstance(intent, EarthbendIntent):
        from ..earthbend import animate_earthbend_land
        return intent.actor, animate_earthbend_land(sink, intent)
    if isinstance(intent, (HarnessIntent, SuspectIntent)):
        from ..permanent_designations import apply_harness_designation, apply_suspect_designation
        apply_designation = apply_harness_designation if isinstance(intent, HarnessIntent) else apply_suspect_designation
        return intent.actor, apply_designation(sink, intent)
    if isinstance(intent, FinishEarthbendIntent):
        from ..earthbend import finish_earthbend_land
        return intent.actor, finish_earthbend_land(sink, intent)
    if isinstance(intent, ReturnEarthbentObjectsIntent):
        from ..earthbend import return_earthbent_objects
        return intent.actor, return_earthbent_objects(sink, intent)
    if isinstance(intent, TokenMillRepeatIntent):
        return intent.actor, execute_token_mill_repeat(sink, intent)
    if isinstance(intent, LibraryBottomResultIntent):
        return intent.actor, commit_library_bottom_creature_result(sink, intent)
    if isinstance(intent, ScheduleExtraCombatIntent):
        from .extra_combat import execute_extra_combat_intent

        return intent.actor, execute_extra_combat_intent(sink, intent)
    if isinstance(intent, ScheduleAdditionalBeginningIntent):
        sink.turn_steps.schedule_additional_beginning(intent.player, source=intent.source_ref)
        return intent.actor, None
    if isinstance(intent, ScheduleAdditionalEndStepIntent):
        from .additional_end_step import commit_additional_end_step

        commit_additional_end_step(sink, intent)
        return intent.actor, None
    if isinstance(intent, ScheduleTurnSkipIntent):
        return intent.actor, tuple(sink.turn_steps.schedule_skip(seat, intent.spec) for seat in intent.players)
    if isinstance(intent,ProhibitLibrarySearchIntent):return intent.actor,apply_library_search_prohibition(sink,actor=intent.actor,source_id=intent.source_id)
    if isinstance(intent, RandomDiscardIntent):
        return intent.actor, execute_random_discard(sink, intent)
    if isinstance(intent, RandomGraveyardReturnIntent):
        return intent.actor, execute_random_graveyard_return(sink,intent)
    if isinstance(intent, TemporaryProtectedAttackPaymentIntent):
        from ..rules.protected_attack_payments import apply_protected_attack_payment
        return intent.actor, apply_protected_attack_payment(sink, intent)
    if isinstance(intent, NoMaximumForGameIntent):
        from .game_hand_size import commit_no_maximum_for_game

        return intent.controller, commit_no_maximum_for_game(sink, intent).effect_id
    if isinstance(intent, CounterBoundAttackRestrictionIntent):
        from ..rules.counter_bound_attack import apply_counter_bound_attack_restriction

        return intent.actor, apply_counter_bound_attack_restriction(sink, intent)
    if isinstance(intent, NextTurnAttackRestrictionIntent):
        from ..rules.next_turn_attack_restrictions import apply_next_turn_attack_restriction
        return intent.actor, apply_next_turn_attack_restriction(sink, intent)
    if isinstance(intent, ScheduleNextDrawResultIntent):
        from .scheduled_next_draw import apply_next_draw_result_intent

        return intent.actor, apply_next_draw_result_intent(sink, intent).effect_id
    if isinstance(intent, TargetCombatDamageMultiplierIntent):
        from .target_combat_damage_multiplier import apply_target_combat_damage_multiplier

        return intent.actor, apply_target_combat_damage_multiplier(sink, intent)
    if isinstance(intent, TemporaryDrawRedirectIntent):
        from .temporary_draw_redirect import apply_temporary_draw_redirect

        return intent.actor, apply_temporary_draw_redirect(sink, intent)
    if isinstance(intent, TemporaryCastRestrictionIntent):
        return intent.actor,apply_temporary_cast_restriction(sink,actor=intent.actor,restriction=intent.restriction,
            target_player=intent.target_player,source_id=intent.source_id)
    if isinstance(intent, DiscardWholeHandsIntent):
        return intent.actor, execute_whole_hand_discard(sink, intent)
    if isinstance(intent, DiscardWholeHandsResultIntent):return intent.actor, execute_discard_result(sink, intent)
    if isinstance(intent, HandLibraryRedrawIntent):
        from ..rules.hand_library_redraw import execute_hand_library_redraw
        return intent.actor, execute_hand_library_redraw(sink, intent)
    if isinstance(intent, BecomeMonarchIntent):
        return intent.player, sink.become_monarch(
            intent.player,
            reason=intent.reason,
        )
    if isinstance(intent, ImpulseAccessIntent):
        from ..rules.impulse_spawn_settlement import resolve_impulse_intent_with_delayed_settlement

        return resolve_impulse_intent_with_delayed_settlement(sink, intent)
    from ..milling import mill_cards, mill_player_batch, mill_request

    if intent.batch_players:
        results = mill_player_batch(sink, tuple(
            mill_request(sink, actor=intent.actor, player=player, count=intent.count, reason=intent.reason)
            for player in intent.batch_players
        ), replacement_selections=intent.replacement_selections)
        if intent.followup is not None:
            return intent.actor, intent.followup.from_committed_results(sink, results)
        return intent.actor, tuple(ref for result in results for ref in result.refs)

    result = mill_cards(
        sink,
        mill_request(
            sink, actor=intent.actor,
            player=intent.player,
            count=intent.count,
            reason=intent.reason,
        ),
        replacement_selections=intent.replacement_selections,
    )
    if intent.followup is not None:
        return intent.player, intent.followup.from_committed_result(sink, result)
    return intent.player, result.refs


def _execute_tap_state_intent(
    sink: SemanticIntentSink,
    intent: TapStateIntent,
) -> tuple[str, object]:
    if isinstance(intent, UntapTurnAttackersIntent):
        from ..rules.main_phase_combat_runtime import resolve_untap_turn_attackers

        return intent.actor, resolve_untap_turn_attackers(sink, intent)
    if isinstance(intent, tap_state.ProhibitAttackingCreaturesNextUntapIntent):
        return intent.actor, tap_state.prohibit_attacking_creatures_next_untap(sink, intent)
    if isinstance(intent, ProhibitNextPlayerUntapIntent):
        return intent.restriction.player, tap_state.schedule_next_player_untap(sink, intent)
    if isinstance(intent, ProhibitNextUntapIntent):
        return intent.object_ref, tap_state.prohibit_next_untap(sink, intent.object_ref,
            actor=intent.actor, reason=intent.reason, logical_object_id=intent.logical_object_id,
            step_count=intent.step_count)
    if isinstance(intent, SetPermanentTappedIntent):
        target_card = (
            next((card for card in sink.state.cards.values() if card.ref == intent.object_ref), None)
            if intent.add_colorless_mana_value else None
        )
        was_untapped = (
            target_card is not None
            and target_card.zone == "battlefield"
            and not target_card.phased_out
            and not target_card.tapped
        )
        result = tap_state.set_permanent_tapped(
            sink,
            intent.object_ref,
            actor=intent.actor,
            tapped=intent.tapped,
            reason=intent.reason,
            logical_object_id=intent.logical_object_id,
            untap_restraint=intent.untap_restraint,
            activation_lock_source_id=intent.activation_lock_source_id,
        )
        if intent.add_colorless_mana_value and was_untapped and target_card is not None and target_card.tapped:
            from ..public_quantity_reductions import public_mana_value

            amount = public_mana_value(sink._effective_card_data(target_card))
            if amount > 0:
                sink.apply_mana_intent(
                    AddManaIntent(
                        player=intent.actor,
                        color="C",
                        amount=amount,
                        actor=intent.actor,
                        reason=intent.reason,
                        source_ref=intent.object_ref,
                    )
                )
        return intent.object_ref, result
    if isinstance(intent, SetPublicPermanentsTappedIntent):
        try:
            result = resolve_public_tap_state_set(
                sink,
                actor=intent.actor,
                spec=intent.spec,
                tapped=intent.tapped,
                reason=intent.reason,
                source_ref=intent.source_ref,
                untap_restraint=intent.untap_restraint,
                lose_unspent_mana=intent.lose_unspent_mana,
                restrain_snapshot_on_player_untap=intent.restrain_snapshot_on_player_untap,
                restrain_snapshot_on_controller_untap=intent.restrain_snapshot_on_controller_untap,
            )
        except PublicTapStateSetError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return intent.actor, result
    cards = tuple(
        next(card for card in sink.state.cards.values() if card.ref == object_ref)
        for object_ref in intent.object_refs
    )
    prior_states = {card.object_id: card.tapped for card in cards}
    result = tuple(
        tap_state.set_permanent_tapped(
            sink,
            object_ref,
            actor=intent.actor,
            tapped=intent.tapped,
            reason=intent.reason,
            semantic_events=False,
        )
        for object_ref in intent.object_refs
    )
    tap_state.dispatch_tap_state_group(
        sink, (card for card in cards if card.tapped != prior_states[card.object_id]),
        tapped=intent.tapped, reason=intent.reason,
    )
    if intent.prohibit_next_untap:
        for card in cards:
            tap_state.prohibit_next_untap(sink, card.ref, actor=intent.actor, reason=intent.reason,
                                         logical_object_id=card.logical_object_id)
    return intent.actor, result


RESOLVING_CAST_CHOICE_INTENTS = (
    MadnessChoiceIntent, MiracleCastChoiceIntent, DiscoverCastIntent, DiscoverCleanupIntent,
    GraveyardCastIntent, DiscardedCardCastIntent, SphinxMillCastIntent, ExileGraveyardCopiesIntent, CommitLinkedCopySet, ResolvingExileLandPlayIntent,
    FirstRevealCastIntent,
    LootSpellDiscardIntent,
    OptionalHandPlotIntent,
    SagaTreasureSacrificeIntent,
    WardWaterbendPaymentIntent,
    NarsetDiscardIntent,
    UltimatumSearchExileIntent,
    UltimatumCastIntent,
    RevealCapturedDrawsIntent, ResolveCapturedDrawCastIntent, ResolveBoundedHandCastIntent,
    ResolveBudgetedCastIntent, ResolveRippleCastIntent, RippleBottomIntent, ResolvingSharedTypeLibraryPlayIntent,
    ResolveQualifiedLibraryCastIntent, CreateNamedCardCopyIntent, SettleNamedCardCopyIntent,
)


def _execute_resolving_cast_choice(sink, intent):
    from ..rules import loot_spell_discard_life, optional_hand_plot, saga_treasure_sacrifice

    linked_result = {
        LootSpellDiscardIntent: loot_spell_discard_life.execute,
        OptionalHandPlotIntent: optional_hand_plot.execute,
        SagaTreasureSacrificeIntent: saga_treasure_sacrifice.execute,
    }.get(type(intent))
    if linked_result is not None:
        return intent.actor, linked_result(sink, intent)
    if isinstance(intent, CreateNamedCardCopyIntent):
        from ..rules.named_card_copy import create_named_copy

        return intent.actor, create_named_copy(sink, intent)
    if isinstance(intent, SettleNamedCardCopyIntent):
        from ..rules.named_card_copy import execute_settlement

        return intent.actor, execute_settlement(sink, intent)
    if isinstance(intent,ResolveRippleCastIntent):
        from ..rules.ripple_casting import execute_ripple_cast
        return intent.actor,execute_ripple_cast(sink,intent)
    if isinstance(intent,RippleBottomIntent):
        from ..rules.revealed_library_bottom import execute_ripple_bottom
        return intent.actor,execute_ripple_bottom(sink,intent)
    if isinstance(intent, ResolveBudgetedCastIntent):
        from ..rules.budgeted_resolving_cast import commit
        return intent.actor, commit(sink,intent)
    if isinstance(intent, ResolveBoundedHandCastIntent):
        from ..rules.bounded_hand_cast import execute_bounded_hand_cast
        return intent.actor, execute_bounded_hand_cast(sink, intent)
    if isinstance(intent, RevealCapturedDrawsIntent):
        from ..drawing.captured_hand_casting import commit_captured_draw_reveal
        return intent.actor, commit_captured_draw_reveal(sink, intent)
    if isinstance(intent, ResolveCapturedDrawCastIntent):
        from ..drawing.captured_hand_casting import execute_captured_draw_cast
        return intent.actor, execute_captured_draw_cast(sink, intent)
    if isinstance(intent, ResolvingSharedTypeLibraryPlayIntent):
        from ..rules.shared_type_library_play import execute_shared_type_library_play
        return intent.actor, execute_shared_type_library_play(sink, intent)
    if isinstance(intent, ResolveQualifiedLibraryCastIntent):
        from ..rules.qualified_library_cast import execute_qualified_library_cast
        return intent.actor, execute_qualified_library_cast(sink, intent)
    if isinstance(intent, ResolvingExileLandPlayIntent):
        sink._play_land(intent.actor, {}, resolving=intent)
        return intent.actor, None
    if isinstance(intent, CommitLinkedCopySet):
        return intent.resolution.actor, execute_linked_copy_set(sink, intent)
    if isinstance(intent, ExileGraveyardCopiesIntent):
        from ..semantic_choices.graveyard_copy_cast import execute_exile_graveyard_copies
        return intent.actor, execute_exile_graveyard_copies(sink, intent)
    if isinstance(intent, FirstRevealCastIntent):
        from ..rules.first_cast_reveal import execute_cast

        return intent.actor, execute_cast(sink, intent)
    if isinstance(intent, WardWaterbendPaymentIntent):
        from ..rules.ward_waterbend import execute_payment

        return intent.actor, execute_payment(sink, intent)
    if isinstance(intent, NarsetDiscardIntent):
        from ..rules.narset_discard_reflexive import execute_discard

        return intent.actor, execute_discard(sink, intent)
    if isinstance(intent, UltimatumSearchExileIntent):
        from ..rules.ultimatum_search import execute_search

        return intent.actor, execute_search(sink, intent)
    if isinstance(intent, UltimatumCastIntent):
        from ..rules.ultimatum_search import execute_cast

        return intent.actor, execute_cast(sink, intent)
    if isinstance(intent, SphinxMillCastIntent):
        from ..rules.sphinx_attack_mill_cast import execute_cast
        return intent.actor, execute_cast(sink,intent)
    if isinstance(intent, DiscardedCardCastIntent):
        from ..rules.discarded_card_cast import execute_discarded_card_cast
        return intent.actor, execute_discarded_card_cast(sink, intent)
    if isinstance(intent, GraveyardCastIntent):
        from ..semantic_choices.targeted_graveyard_cast import execute_targeted_graveyard_cast
        execute_targeted_graveyard_cast(sink, intent)
        return intent.effect["player"], None
    if isinstance(intent,DiscoverCastIntent):
        from ..discover_casting import execute_discover_cast
        execute_discover_cast(sink,intent)
        return intent.actor, None
    if isinstance(intent,DiscoverCleanupIntent):
        from ..discover_cleanup import execute_discover_cleanup
        return intent.actor, execute_discover_cleanup(sink,intent)
    if isinstance(intent, MiracleCastChoiceIntent):
        from ..drawing.miracle_casting import execute_miracle_cast_choice
        execute_miracle_cast_choice(sink, intent)
    else:
        sink.madness_choice_intent(intent)
    return intent.source.card_ref or intent.actor, None


def _synchronize_instruction_observers(sink):
    from ..rules.city_blessing import synchronize_citys_blessing
    synchronize_citys_blessing(sink, reason='semantic instruction committed')
    from ..rules.state_triggers import observe_public_state_triggers
    observe_public_state_triggers(sink)
    if getattr(getattr(sink, 'state', None), 'soulbond_pairs', None):
        from ..soulbond_state import reconcile_soulbond_pairs
        reconcile_soulbond_pairs(sink)


from ..rules.retained_die_roll import with_retained_die_choice
from ..rules.night_shift_dice import with_night_shift_die_choice


@with_night_shift_die_choice
@with_retained_die_choice
def prepare_stack_resolution_effect(
    host, item, raw_effect: Mapping[str, Any], *, instruction_pointer: int = 0,
) -> dict[str, Any] | None:
    """Resolve one available instruction without changing its position in the program."""
    from ..chosen_attack_turn_model import DESTROY as DESTROY_CHOSEN_NONATTACKERS
    if raw_effect.get("op") == DESTROY_CHOSEN_NONATTACKERS:
        from ..rules.chosen_attack_turn import resolve_chosen_nonattackers

        return resolve_chosen_nonattackers(host, item, raw_effect)
    handled, bound = prepare_source_bound_resolution(host, item, raw_effect, instruction_pointer)
    if handled:
        return bound
    from ..rules.linked_exile_owner_tokens import FIELD as LINKED_EXILE_OWNER_TOKEN_FIELD

    if LINKED_EXILE_OWNER_TOKEN_FIELD in raw_effect:
        from ..rules.linked_exile_owner_tokens import bind_linked_exile_owner_tokens

        try:
            return bind_linked_exile_owner_tokens(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.currency_converter_linked import (
        SPEND_OP as LINKED_DISCARD_SPEND_OP,
        bind_linked_discard_exile_source,
        bind_linked_discard_spend,
        uses_linked_discard_exile,
    )

    if raw_effect.get("op") == LINKED_DISCARD_SPEND_OP:
        try:
            return bind_linked_discard_spend(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if uses_linked_discard_exile(raw_effect):
        try:
            raw_effect = bind_linked_discard_exile_source(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..card_overrides import normalize_game_record_v3_effect
    from ..rules.entry_return_payment import ENTRY_RETURN_PAYMENT_VERSION_FIELD, bind_checked_entry_return_payment
    from ..scheduled_player import scheduled_player_instruction_is_impossible
    from ..rules.event_outcome_shapes import cast_event_token_recipient_has_left_game
    from ..end_combat_counterpart_model import END_COMBAT_COUNTERPART_FIELD

    from ..rules.post_exchange_token import POST_EXCHANGE_TOKEN_VERSION_FIELD, bind_post_exchange_token
    from ..fixed_effect_payment import EQUIPPED_DEATH_LIFE_DRAW_FIELD, bind_equipped_death_life_draw

    if EQUIPPED_DEATH_LIFE_DRAW_FIELD in raw_effect:
        try:
            return bind_equipped_death_life_draw(item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if POST_EXCHANGE_TOKEN_VERSION_FIELD in raw_effect:
        try:
            return bind_post_exchange_token(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if END_COMBAT_COUNTERPART_FIELD in raw_effect:
        from ..end_combat_counterpart_runtime import bind_end_combat_counterpart_result

        try:
            return bind_end_combat_counterpart_result(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    if cast_event_token_recipient_has_left_game(host, item, raw_effect):
        return None
    from ..rules.first_main_named_copy import FIELD as FIRST_MAIN_COPY_FIELD, bind_effect as bind_first_main_copy

    if FIRST_MAIN_COPY_FIELD in raw_effect:
        try:
            raw_effect = bind_first_main_copy(item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if raw_effect is None:
            return None
    from ..rules.combat_source_power_subtype import FIELD as OPTIONAL_POWER_SUBTYPE_FIELD, bind_effect as bind_optional_power_subtype
    if OPTIONAL_POWER_SUBTYPE_FIELD in raw_effect:
        try:
            raw_effect = bind_optional_power_subtype(item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if raw_effect is None:
            return None
    if 'optional_target_result' in raw_effect:
        from ..rules.optional_target_results import bind_optional_target_result
        try:
            raw_effect = bind_optional_target_result(raw_effect, item.targets)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if raw_effect is None:return None

    if scheduled_player_instruction_is_impossible(host, item, raw_effect):
        host._log(
            item.controller, 'effect.player.skipped',
            f'Skipped a part of {item.ref} for a player who left the game.',
            {'stack': item.ref, 'operation': raw_effect.get('op'),
             'player': item.context['player'], 'reason': 'scheduled_player_departed'},
            importance=1,
        )
        return None

    from ..rules.reanimation_followup import bind_returned_creature_counter_subjects

    try:
        raw_effect = bind_returned_creature_counter_subjects(host, raw_effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if raw_effect is None:
        return None
    scoped_item, raw_effect = _bind_event_resolution_results(host, item, raw_effect)
    if raw_effect is None:
        return None
    optional_usage, available = _optional_result_scope(host, scoped_item, raw_effect)
    if not available:
        return None
    from ..stack_counter import bind_conditional_stack_counter

    bound_effect = host._semantic_value(raw_effect, scoped_item)
    if bound_effect is None:
        return None
    effect = normalize_game_record_v3_effect(bound_effect)
    if raw_effect.get("op") == "choose_option":
        from .tap_state_handlers import bind_optional_equipped_tap_state

        effect = bind_optional_equipped_tap_state(host.state, raw_effect, effect)
        if effect is None:
            return None
    from ..rules.attacking_entry_copy import materialize_copy, uses_copy

    if uses_copy(raw_effect):
        # Populate already chose a token at resolution. The destination handler
        # validates its incarnation at preparation and again at completion.
        # Only the targeted entry copy needs an attacking target snapshot.
        if raw_effect.get("token_entry_version") == 7 and "populate_identity" in raw_effect:
            return effect
        try:
            return materialize_copy(host, scoped_item, raw_effect, effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from .fixed_target_set_handlers import bind_revalidated_tap_target_cards

    effect = bind_revalidated_tap_target_cards(scoped_item, raw_effect, effect)
    from ..counter_placement_sets import bind_counter_receipt_source_exclusion
    from ..rules.affected_player_discard_capability_shapes import bind_equipped_damage_discard_player
    from ..rules.conditional_target_preparation import bind_resolution_target_color
    from ..rules.entry_x_support import entry_x_support_has_no_targets

    try:
        if entry_x_support_has_no_targets(scoped_item, raw_effect, effect):
            return None
        effect = bind_counter_receipt_source_exclusion(
            host, scoped_item, bind_equipped_damage_discard_player(host.state, raw_effect, effect),
        )
        if effect is not None:
            effect = bind_resolution_target_color(host, scoped_item, raw_effect, effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if effect is None:
        return None
    from ..rules.temporary_occurrence_copy import TEMPORARY_OCCURRENCE_COPY_OPERATION, bind_temporary_occurrence_copy
    if effect.get("op") == TEMPORARY_OCCURRENCE_COPY_OPERATION:
        try:
            return bind_temporary_occurrence_copy(host, scoped_item, raw_effect, effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..source_tap_effect import OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION, SOURCE_CONTROL_UNTAP_FIELD

    if (effect.get("op") == "tap" and raw_effect.get(SOURCE_CONTROL_UNTAP_FIELD) == OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION
            and effect.get("card") is None):
        return None
    effect = bind_conditional_stack_counter(host, scoped_item, raw_effect, effect)
    if effect is None:
        return None
    if ENTRY_RETURN_PAYMENT_VERSION_FIELD in raw_effect:
        effect = bind_checked_entry_return_payment(host, scoped_item, raw_effect, effect)
    return _finalize_stack_resolution_effect(host, item, scoped_item, raw_effect, effect, optional_usage)


def execute_prepared_composition_movement(sink: SemanticIntentSink, plan: IntentPlan, prepared) -> object:
    if len(plan.intents) != 1 or not isinstance(plan.intents[0], MoveObjectsSimultaneouslyIntent):
        raise SemanticNodeError("Prepared physical departures require their one movement intent")
    intent, = plan.intents
    result = sink.move_objects_simultaneously_intent(intent, prepared_composition=prepared)
    _synchronize_instruction_observers(sink)
    return {intent.actor: result} if plan.result_shape == "by_player" else result


def _execute_mana_or_designation_intent(sink, intent):
    if isinstance(intent, NameStickerPlacementIntent):
        return intent.object_id, commit_placement(sink, intent)
    if isinstance(intent, AddManaIntent):
        return intent.player, sink.apply_mana_intent(intent)
    return intent.object_ref, sink.set_card_designation_intent(intent)


def _execute_single_intent(sink: SemanticIntentSink, intent: object) -> tuple[str, object]:
    """Dispatch one intent and retain its result key for the enclosing plan."""
    if isinstance(intent,CREATION_INTENT_TYPES):
        return execute_creation_intent(sink,intent)
    if isinstance(intent,AscendIntent):
        from ..rules.city_blessing import award_citys_blessing
        return (intent.player,award_citys_blessing(sink,intent.player,reason=intent.reason))
    if isinstance(intent, STACK_INTENT_TYPES):
        return execute_stack_intent(sink, intent)
    if isinstance(intent, PLAYER_INTENT_TYPES):
        return _execute_player_intent(sink, intent)
    if isinstance(intent, TAP_STATE_INTENT_TYPES):
        return _execute_tap_state_intent(sink, intent)
    if isinstance(intent, UntapAllCreaturesIntent):
        result = tap_state.untap_all_creatures(
            sink,
            actor=intent.actor,
            reason=intent.reason,
        )
        return ("creatures", result)
    if isinstance(intent, PERMANENT_OBJECT_INTENT_TYPES):
        return _execute_permanent_object_intent(sink, intent)
    if isinstance(intent, PaidDepartureDamageIntent):
        return intent.controller, queue_paid_damage(sink, intent)
    if isinstance(intent, FlipSourcePermanentIntent):
        from ..permanent_transform import commit_source_flip

        return intent.card_ref, commit_source_flip(sink, intent)
    if isinstance(intent, (NameStickerPlacementIntent, AddManaIntent, SetCardDesignationIntent)):
        return _execute_mana_or_designation_intent(sink, intent)
    if isinstance(intent, BecomeMonstrousIntent):
        result = sink.become_monstrous_intent(intent)
        return (intent.object_ref, result)
    if isinstance(intent, BecomeRenownedIntent):
        result = sink.become_renowned_intent(intent)
        return (intent.object_ref, result)
    if isinstance(intent, RECORDING_INTENT_TYPES):
        return _execute_recording_intent(sink, intent)
    if isinstance(intent, ZoneMoveIntent):
        result = sink.move_object_intent(intent)
        return (intent.object_ref, result)
    if isinstance(intent, UnearthIntent):
        result = resolve_unearth_intent(sink, intent)
        return (intent.card_ref, result)
    if isinstance(intent, NinjutsuEntryIntent):
        result = resolve_ninjutsu_entry(sink, intent)
        return (intent.source_ref, result)
    if isinstance(intent, EncoreTokensIntent):
        result = resolve_encore_tokens(sink, intent)
        return (intent.source_ref, result)
    if isinstance(intent, SelfZoneMoveIntent):
        result = resolve_self_zone_move(sink, intent)
        return (intent.card_ref, result)
    if isinstance(intent,ExploitSacrificeIntent):
        result=sink.exploit_sacrifice_intent(intent)
        return (intent.actor,result)
    if isinstance(intent, MoveObjectsSimultaneouslyIntent):
        result = sink.move_objects_simultaneously_intent(intent)
        return (intent.actor, result)
    if isinstance(intent, RESOLVING_CAST_CHOICE_INTENTS):
        return _execute_resolving_cast_choice(sink, intent)
    if isinstance(intent, LIBRARY_INTENT_TYPES):
        return _execute_library_intent(sink, intent)
    if isinstance(intent, RecordZoneMoveIntent):
        sink.record_zone_move_intent(intent)
        return (intent.object_ref, None)
    if isinstance(intent, LIFE_INTENT_TYPES):
        return execute_life_intent(sink,intent)
    if isinstance(intent, COUNTER_PLACEMENT_INTENT_TYPES):
        return _execute_counter_placement_intent(sink, intent)
    if isinstance(intent, RemoveCountersIntent):
        result = execute_counter_removal(sink, intent)
        return (_COUNTER_RESULT_KEY, result)
    if isinstance(intent, RemoveCounterBatchIntent):
        return (_COUNTER_RESULT_KEY, sink.remove_counter_batch_intent(intent))
    if isinstance(intent, LoyaltyRemovalForImpulseIntent):
        return (_COUNTER_RESULT_KEY, sink.remove_loyalty_for_impulse_intent(intent))
    if isinstance(intent, SagaLoreRewardIntent):
        return (_COUNTER_RESULT_KEY, sink.commit_saga_lore_reward_intent(intent))
    if isinstance(intent, COUNTER_MOVEMENT_INTENT_TYPES):
        from ..rules.counter_movement import execute_counter_movement
        return (_COUNTER_RESULT_KEY, execute_counter_movement(sink, intent))
    if isinstance(intent, (RemoveAllCountersIntent, AllPermanentCountersThenTokenExileIntent, RemoveAllOpponentCountersIntent)):
        result = sink.remove_all_counters_intent(intent)
        return (_COUNTER_RESULT_KEY, result)
    if isinstance(intent, (EliminatePlayersIntent, WinGameIntent)):
        sink.player_outcome_intent(intent)
        return ("players", None)
    if isinstance(intent, CreateTokenIntent):
        result = sink.create_token_intent(intent)
        return (intent.controller, result)
    if isinstance(intent, CopyControlledTokensIntent):
        result = sink.copy_controlled_tokens_intent(intent)
        return (intent.controller, result)
    if isinstance(intent, AddSubtypeIntent):
        result = sink.add_subtype_intent(intent)
        return (intent.object_ref, result)
    if isinstance(intent, GrantZoneObjectKeywordIntent):
        result = sink.grant_zone_object_keyword_intent(intent)
        return (intent.object_ref or intent.actor, result)
    if isinstance(intent, ProliferateIntent):
        result = sink.proliferate_intent(intent)
        return (intent.actor, result)
    if isinstance(intent, DealFixedDamageSetIntent):
        result = sink.deal_fixed_damage_set_intent(intent)
        return (intent.source_ref, result)
    if isinstance(intent, DomainEffectIntent):
        result = sink.apply_domain_effect_intent(intent)
        return (intent.operation, result)
    raise TypeError(f"Unsupported semantic intent {type(intent).__name__}")


def _prepare_intent_routes() -> dict[type, int]:
    if _quorune_rules_native is None:
        return {}
    try:
        source = "\n".join(getsource(_execute_single_intent).splitlines())
    except (OSError, TypeError):
        return {}
    if sha256(source.encode("utf-8")).hexdigest() != _quorune_rules_native.SEMANTIC_INTENT_SOURCE_SHA256:
        return {}

    def selector_types(selectors):
        for selector in selectors:
            if type(selector) is tuple:
                yield from selector_types(selector)
            else:
                yield selector

    scope = globals()
    groups = [
        tuple(selector_types(scope.get(name) for name in names))
        for names in _quorune_rules_native.SEMANTIC_INTENT_SELECTORS
    ]
    for group in groups:
        if not group or any(type(selector) is not type for selector in group):
            return {}
    return {
        selector: next(index for index, group in enumerate(groups) if issubclass(selector, group))
        for group in groups for selector in group
    }


_REFERENCE_INTENT_DISPATCH = _execute_single_intent
_PREPARED_INTENT_ROUTES = _prepare_intent_routes()


def execute_intent_plan(sink: SemanticIntentSink, plan: IntentPlan) -> object:
    if any(isinstance(intent, DrawCardsIntent) for intent in plan.intents):
        raise SemanticNodeError("Draw intents require the replacement-aware draw coordinator")
    results: list[tuple[str, object]] = []
    routes = _PREPARED_INTENT_ROUTES if _execute_single_intent is _REFERENCE_INTENT_DISPATCH else {}
    scope = globals()
    builtin_scope = _REFERENCE_INTENT_DISPATCH.__builtins__
    for intent in plan.intents:
        route = routes.get(type(intent))
        if route is None:
            results.append(_execute_single_intent(sink, intent))
        else:
            results.append(_quorune_rules_native.dispatch_semantic_intent((sink, intent), scope, builtin_scope, route))
    _synchronize_instruction_observers(sink)
    if plan.result_shape == "by_player":
        return dict(results)
    return results[0][1]
