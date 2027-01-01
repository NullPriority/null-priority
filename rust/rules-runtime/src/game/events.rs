use super::artifacts::{AbilityId, Catalog, ManaColor};
use super::layers::CharacteristicFacts;
use super::scheduler::SchedulerEvent;
use super::state::{ObjectRef, SeatId, State, StateError, Zone};
use super::wire::Target;
use serde::{Deserialize, Serialize};
use std::fmt::{self, Display, Formatter};

mod board_mana;
mod combat_observers;
pub(crate) mod chosen_type;
pub use subscriptions::ChosenTypeEntryRecipient;
pub(crate) mod committed_tokens;
pub(crate) use combat_observers::{controlled_player_hit, controlled_trample_damage_total, received_combat_damage};
pub(crate) use combat_observers::is_trample_damage_cohort;
mod counters;
pub(crate) use combat_observers::publish_damage as publish_combat_damage_observers;
mod damage;
pub(crate) mod departures;
pub mod death_observers;
mod destruction_regeneration;
mod draw_progress;
mod first_draw_reveal;
mod entry;
mod entry_observers;
pub(crate) use entry_observers::shares_public_name;
mod entry_precommit;
mod event_context;
mod event_time_index;
pub use event_context::{EventChanges, EventScope, event_changes, event_scope, hand_change_owner};
pub(crate) mod haunt;
mod history;
mod library_disclosure;
pub(crate) use library_disclosure::{discard_receipt, own_graveyard_play_declaration, publish_airbend_arrival, publish_own_graveyard_permanent_play};
mod library_results;
pub(crate) mod investigations;
mod life;
pub(crate) use life::apply_simultaneous_life_gains;
pub(crate) mod player_speed;
pub(crate) mod initiative;
mod life_replacement;
pub(crate) use life_replacement::{
    expire_life_gain_prohibitions, lock_life_total_this_turn, prohibit_life_gain_this_turn,
};
mod mana_potential;
pub(crate) use mana_potential::opponent_colorless_land_count;
mod mana_production;
pub(crate) use mana_production::mana_bundle_before;
mod modifiers;
pub(crate) mod occurrences;
mod owner;
mod replacement_order;
pub(crate) mod revealed_payment;
pub(crate) mod scalar_mana;
pub(crate) mod subscriptions;
pub(crate) mod tap;
mod triggers;
mod turn_occurrences;
mod token_observers;
mod renown;
pub(crate) use renown::publish as publish_renown;
mod zone;
pub(crate) use zone::publish_distributed_token_entries;

pub(crate) use counters::commit_counters_recording_types;
pub(crate) use counters::prepare_player_counter_choices;
pub(crate) use counters::prepare_selected_counter_payment;
pub(crate) use counters::allows_permanent_counter_placement;
pub use counters::{
    CounterAmountUpdate, CounterDirection, CounterPaymentCause, CounterReceipt, PaidCounterRemoval,
    PreparedCounters, ResolvedCounterLeg, commit_counters, commit_counters_with_catalog,
    counter_name, prepare_counter_payment, prepare_resolved_counters,
    prepare_resolved_counters_with_actor, validate_paid_counter_removal,
};
pub(crate) use damage::prohibit_prevention_this_turn;
pub use damage::{
    CombatDamageSourceFacts, DamageContinuation, DamageDraft, DamageKeywords, DamageModifier, DamageModifierEffect,
    DamageOutcome, DamageProgress, DamageProposal, DamageScope, DamageSource, DamageTarget, DynamicShieldFilter, ModifierId,
    NewDamageModifier, PreventionAftermath, PreventionAmount, ReplacementChoice, ReplacementOption,
    ReplacementSelection, SourceColors, commit_combat_damage, commit_damage_with_catalog,
    commit_damage_with_catalog_cause, damage_outcome, expire_damage_modifiers, prepare_damage_with_catalog,
    register_damage_modifier, resume_damage_with_catalog,
    validate_damage_continuation_with_catalog,
};
pub use departures::{
    CapturedDeparture, DepartureCause, DepartureDemand, DepartureHistory, DepartureReceipt,
    PaidDepartureKind, QuantityDemand, departure, paid_departure, paid_selected_departure,
};
pub(crate) use departures::{capture_elimination_departures, is_current_turn_discard_arrival, publish_elimination_departures};
pub(crate) use destruction_regeneration::validate_regeneration_targets;
pub use destruction_regeneration::{
    DeathExileMark, DestructionCause, DestructionChoice, DestructionContinuation, DestructionDraft,
    DestructionOption, DestructionOutcome, DestructionProgress, DestructionProposal,
    DestructionReplacement, DestructionSelection, commit_destructions, expire_death_exile_marks,
    expire_regeneration_shields, grant_regeneration_shield, grant_controlled_regeneration_shields, grant_source_regeneration_shield,
    has_death_exile_mark, mark_death_exile, prepare_destruction_progress,
    prepare_destructions, prune_death_exile_marks,
    resume_destruction, validate_destruction_continuation,
};
pub(crate) use draw_progress::{commit_draw_with_miracle_window, drawn_card_matches, effective_draw_amount_before_attempts, historical_first_draw};
pub use draw_progress::{
    DrawProgress, DrawReason, DrawReplacementKind, DrawReplacementOutcome,
    DrawReplacementProgress, DrawReplacementSpec, DrawResult, DrawWithReplacementResult,
    OpeningDrawReason, PrivateDrawOccurrence, TeamDrawOrder, active_draw_multipliers,
    available_dredge_options, can_apply_dredge, commit_draw_one,
    commit_draw_one_with_replacements, commit_dredge_draw, commit_opening_draw,
    commit_win_empty_library, effective_draw_amount, has_win_empty_library, is_own_draw_step,
    multiply_draw_amount, order_team_draws, own_draw_step_draws_this_turn,
    owner_draw_occurrence, prepare_draw_one, validate_draw_continuation,
};
pub use history::event_at;
pub(crate) use history::{crime_events_in_turn, event_at_rows, has_committed_crime_in_turn};
pub use event_time_index::{EventTimePhase, EventTimeStamp};
pub(crate) use history::controller_had_battlefield_departure_this_turn;
pub use library_disclosure::{
    ExileFace, FaceUpExileProof, LibraryRevealReceipt, face_up_exile_proof_matches, face_up_exile_proof_matches_timing,
    public_library_top_matches, publish_effect_discard, publish_face_up_exile,
    publish_face_up_exile_with_duration, publish_selected_library_reveal, reveal_public_library_top, shuffle_library_for_effect,
    validate_held_public_library_reveal, validate_owner_library_shuffle,
};
pub(crate) use library_disclosure::{
    publish_hand_disclosure, publish_attacking_opponent_top, publish_opponent_top_for_turn,
    publish_combat_impulse_exile,
    is_controller_end_step, publish_end_step_opponent_top, publish_opponent_top_prefix_until_next_own_turn,
    reveal_public_library_top_caused, shuffle_library_below_selection,
    validate_held_public_library_reveal_caused,
};
pub(crate) use library_results::explorer_facts;
pub use library_results::{
    CommittedLibraryAction, EntryRequirement, LibraryActionKind, move_zone_search_result,
    publish_library_result,
};
pub use life::{
    LifeBatch, LifeGainPlan, apply_life_batch, apply_life_gain, can_pay_life,
    can_pay_life_with_catalog, exchange_life_totals, exchange_life_with_value, lose_life,
    lose_life_batch, pay_life, pay_life_with_event,
};
pub use life_replacement::{
    LifeChangeResolution, LifeReplacementPlayerScope, LifeReplacementRule, is_life_gain_prohibited,
    is_life_total_locked, resolve_life_gain, resolve_life_loss,
};
pub use replacement_order::{
    ReplacementClass, ReplacementResumeKind, ReplacementResumeTarget, TokenBatchEntry,
    TokenBatchOutcome, TokenCreatureChoice, TokenDescriptor, TokenReplacementRuleRef,
    apply_token_creation_replacements, next_offer_for_resume, validate_resume_candidates,
};
pub(crate) use life::pay_activation_life;
pub(crate) use mana_production::{exact_mana_cost_payment, mana_modes};
pub(crate) use mana_production::{
    produce_chosen_effect_mana, produce_effect_mana, produce_fixed_effect_mana,
    publish_resolution_mana_paid, publish_resolution_mana_paid_with_catalog,
};
pub(crate) use modifiers::{
    build_chosen_source_shield_modifier,
    register_chosen_source_redirection, register_chosen_source_shield,
};
pub(crate) use mana_production::attack_target_limit;
pub use mana_production::{
    ManaLotSpec, ManaProductionProposal, ManaProductionReceipt, PreparedManaProduction,
    commit_mana_production, commit_mana_production_with_undo, final_mana_sources,
    mana_was_produced_by_treasure,
    prepare_mana_production,
};
pub(crate) use occurrences::publish_spell_mana_paid;
pub use occurrences::{
    PreparedTargetAnnouncement, TargetedPermanent, TriggerContext, TriggerReceiptId,
    attack_recipient_for_trigger, bound_soulbond_entry,
    defending_player_for_block_pair_trigger,
    prepare_target_announcement, publish_target_announcement,
    bound_spell_x, bound_zone_cohort_count, damage_source_for_object,
    damage_source_for_resolution, has_waiting_triggers, intervening_condition_holds,
    commit_effect_phase_out, commit_goad, commit_untap_phasing, discover_class_level_changed, discover_mutated, discover_unblocked_attackers, publish_action_event, publish_attack_declaration, publish_blocking_pairs,
    publish_became_monstrous, publish_class_level_changed, publish_committed_draw,
    publish_exerted, publish_exploited, publish_soulbond,
    publish_step,
    validate_trigger_receipt, validate_waiting_trigger_receipts,
};
pub(crate) use occurrences::{
    discover_attachment_changed, publish_transformation, publish_room_unlocked,
};
pub use owner::{change_permanent_control, change_permanent_control_caused};
pub use subscriptions::{
    EntryCastPopulation,
    AttachmentTargetKind, AttackSubject, BecameTargetSubject, BecomesBlockedSubject, BlockSubject,
    BoundMember, Cardinality, CaseSolveCondition, CasterScope, DamageRecipientKind, DrawFacts, DrawMode,
    EntryComparison, InterveningCondition, LibraryTiming, LifeGainScope, PlayerAttackedAttacker, PlayerAttackedDefender,
    SelfCombatDamageRecipient, SourceRoster, StackKindFilter, StepPlayer, SubjectRelation,
    PaidEntryCopyReceipt, Subscription, Timing, UsageLimit, ZoneDetails, ZoneTiming,
};
pub(crate) use occurrences::{bound_enlist_donor, publish_enlisted,
    claim_optional_trigger_result, optional_trigger_result_available};
pub(crate) use tap::commit_public_tap_state_snapshot;
pub use tap::{CommittedTapCause, SelectedTapPayment, TapManaScope, commit_ordinary_tap, commit_ordinary_taps};
pub(crate) use tap::pay_temporary_activation_tap;
pub(crate) use tap::{attached_untap_prohibited, pay_power_cost_tap, pay_selected_tap, validate_selected_tap_payment};
pub(crate) use triggers::{created_token_group_firing, granted_turn_loss_firing};
pub(crate) use triggers::reanimation::{bound_departure, has_leave_to_exile, register_departure};
pub use triggers::{
    DelayClock, DelayedTriggerId, Trigger, TriggerId, TriggerOrder, TriggerProgress, TriggerSpec,
    advance_delays, enqueue_reflexive_trigger, has_waiting_trigger_from, next_triggers,
    order_triggers, schedule_trigger, schedule_registered_trigger, validate_trigger_order,
    DelayRepetition, DelayedRegistration, DelayedTriggerRef,
};
pub(crate) use triggers::{enqueue_state_trigger, waiting_triggers_for_source};
pub use turn_occurrences::controller_created_token_this_turn;
pub(crate) use turn_occurrences::controller_tokens_created_this_turn;
pub(crate) use turn_occurrences::opponent_dealt_damage_this_turn;

/// Read committed mana events so a declined or countered trigger does not
/// consume a result limit. Old incarnations and other players are independent.
pub(crate) fn mana_added_by_ability_this_turn(
    state: &State, actor: SeatId, source: ObjectRef, ability: &str,
) -> Result<bool, EventError> {
    if !has_event_time(state) {
        return Err(EventError::Unsupported("mana result limit requires event time"));
    }
    Ok(journal(state).iter().rev().any(|event|
        matches!(&event.kind, EventKind::ManaProduced {
            seat, source: actual, ability: key, bundle, ..
        } if *seat == actor && *actual == source && key == ability && bundle.iter().any(|&n| n > 0))
            && event_time(state, event.id).is_some_and(|time| time.turn_sequence == state.turn_sequence())
    ))
}


pub(crate) use zone::commit_bestowed_spell_to_stack;
pub(crate) use zone::AttackingHandEntry;
pub use zone::{
    ConditionalEntryCounter, LibraryPlacement, MadnessRedirect, ZoneArrival, ZoneChoice,
    ZoneChoiceKind,
    ZoneContinuation, ZoneDeparture, ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal,
    ZoneSelection, commit_zone_change, commit_zone_change_attached,
    commit_zone_change_with_demands, madness_discard_redirect, move_stack_spell_zone, move_zone,
    move_zone_attached, move_zone_for_cost, move_zones, move_zones_for_cost, prepare_zone_change,
    prepare_zone_with_options, publish_created_token_entries, publish_token_entries,
    publish_token_entry, publish_zone_change, resume_zone_change, validate_zone_continuation,
};
pub(crate) use zone::{
    commit_effect_sacrifices,
    enter_face_down, ResolvedZoneMoves, commit_permitted_zone_change, commit_stack_spell_zone,
    commit_stack_spell_zone_with_attachment,
    move_stack_spell_zone_positioned,
    validate_permitted_zone_arrival, commit_hand_special_exile, place_disguised_spell, resolve_disguised_spell,
};

pub(crate) fn historical_battlefield_control(
    state: &State, event: EventId, object: ObjectRef, controller: SeatId,
) -> bool {
    history::crime_object_at(state, event, object) == Some((Zone::Battlefield, controller))
}

#[derive(Debug)]
pub enum EventError {
    Invalid(&'static str),
    Unsupported(&'static str),
    State(StateError),
    Dependency(super::wire::Error),
}

impl Display for EventError {
    fn fmt(&self, formatter: &mut Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(message) => write!(formatter, "invalid event transaction: {message}"),
            Self::Unsupported(message) => {
                write!(formatter, "unsupported event capability: {message}")
            }
            Self::State(error) => write!(formatter, "{error}"),
            Self::Dependency(error) => write!(formatter, "event dependency: {error}"),
        }
    }
}

impl std::error::Error for EventError {}

impl From<StateError> for EventError {
    fn from(error: StateError) -> Self {
        Self::State(error)
    }
}

#[derive(Clone, Copy, Debug, Default, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct EventId(pub u64);

/// A public attachment reference captured by the authorized activation owner.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationAttachmentSnapshot {
    pub equipped: Option<ObjectRef>,
}

impl EventId {
    fn is_zero(&self) -> bool {
        self.0 == 0
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Event {
    pub id: EventId,
    pub cause: Option<EventId>,
    pub kind: EventKind,
}

/// Locked Offering price and the exact sacrifice occurrence paid for the cast.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OfferingPayment {
    pub subject: ObjectRef,
    pub departure: EventId,
    pub credit: crate::game::artifacts::ManaCost,
    pub colored: [u32; 6],
    pub generic: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "data", rename_all = "snake_case")]
pub enum EventKind {
    Scheduler(SchedulerEvent),
    Combat(super::combat::CombatEvent),
    StateBased(super::sba::SbaEvent),
    InitiativeChanged {
        previous: Option<SeatId>,
        current: Option<SeatId>,
        origin: initiative::InitiativeOrigin,
    },
    DungeonEntered {
        owner: SeatId,
        visit: super::effects::dungeon::DungeonVisit,
        source: ObjectRef,
        mode: super::effects::dungeon::VentureMode,
    },
    DungeonCompleted {
        owner: SeatId,
        visit: super::effects::dungeon::DungeonVisit,
        source: ObjectRef,
    },
    TriggerDiscovered {
        occurrence: Trigger,
    },
    LandPlayed {
        seat: SeatId,
        land: ObjectRef,
    },
    /// The exact exile movement is the cause. A foretold face stays private.
    HandExileSpecialAction {
        seat: SeatId,
        action: crate::game::wire::ExileForLaterKind,
        spent: super::state::ManaPool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>,
    },
    ManaAdded {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        color: ManaColor,
        amount: u32,
    },
    ManaProduced {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        bundle: [u32; 6],
        #[serde(default, skip_serializing_if = "Option::is_none")]
        input_spent: Option<crate::game::artifacts::ManaBundle>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        restriction: Option<crate::game::artifacts::ManaSpendRestriction>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        treasure: bool,
    },
    TriggeredManaProduced {
        seat: SeatId,
        producer: ObjectRef,
        provider: ObjectRef,
        ability: AbilityId,
        bundle: crate::game::artifacts::ManaBundle,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        treasure: bool,
    },
    DayNightChanged {
        previous: Option<crate::game::effects::designations::DayNightDesignation>,
        current: crate::game::effects::designations::DayNightDesignation,
    },
    PermanentTransformed {
        before: CharacteristicFacts,
        after: CharacteristicFacts,
        from_face: super::state::FaceState,
        to_face: super::state::FaceState,
    },
    TapChanged {
        before: CharacteristicFacts,
        tapped: bool,
        cause: CommittedTapCause,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        payment: Option<SelectedTapPayment>,
    },
    LibraryAction {
        actor: SeatId,
        owner: SeatId,
        action: LibraryActionKind,
    },
    ManaUndone {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        bundle: crate::game::artifacts::ManaBundle,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
    },
    SpellManaPaid {
        seat: SeatId,
        source: ObjectRef,
        spent: crate::game::state::ManaPool,
    },
    ResolutionManaPaid {
        stack: crate::game::state::StackId,
        payer: SeatId,
        spent: super::state::ManaPool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target_spell: Option<crate::game::state::StackId>,
    },
    Cycled {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        discard_event: EventId,
    },
    /// CR 701.31a: emitted once when a permanent transitions from not monstrous
    /// to monstrous. Never emitted when the permanent is already monstrous.
    BecameRenowned {
        permanent: CharacteristicFacts,
    },
    BecameMonstrous {
        permanent: ObjectRef,
        controller: SeatId,
        amount: u32,
    },
    /// CR 701.39a: emitted when a permanent is exerted as part of an optional
    /// attack cost, linked to the exact companion trigger `linked_program`.
    PermanentExerted {
        permanent: ObjectRef,
        controller: SeatId,
        linked_program: String,
    },
    /// CR 702.110b/c: emitted when an exploit ability's controller actually
    /// sacrifices a creature as that ability resolves while the exploiting
    /// creature is on the battlefield (or sacrifices itself).
    Exploited {
        source: ObjectRef,
        sacrificed: ObjectRef,
        controller: SeatId,
        zone_event: EventId,
    },
    FixedAlternateAuthorized {
        seat: SeatId,
        source: ObjectRef,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        land: Option<CharacteristicFacts>,
    },
    AbilityActivated {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        equipment_attachment: Option<ActivationAttachmentSnapshot>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        payer_cost: Option<super::artifacts::activation_requirements::PayerCostReceipt>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        permanent_types: Vec<super::artifacts::CardType>,
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        targets: Vec<Target>,
        spent: [u32; 6],
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>,
        /// Fixed at announcement, even if a price modifier later leaves play.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        waterbend: Option<super::artifacts::cost::WaterbendPayment>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        loyalty_x: Option<u32>,
        /// Authored mana X for a Channel damage activation, sealed at commitment.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        channel_x: Option<u32>,
    },
    TargetsAnnounced {
        stack: super::state::StackId,
        actor: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        targets: Vec<Target>,
        permanents: Vec<TargetedPermanent>,
    },
    GraveyardFlashbackExpired { turn: u64 },
    GraveyardFlashbackGranted {
        actor: SeatId,
        source: super::state::StackId,
        ability: AbilityId,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mode: Option<super::artifacts::cost::ModeId>,
        cards: Vec<ObjectRef>,
    },
    PrintedManaSymbolPaid {
        spell: ObjectRef,
        actor: SeatId,
        ability: AbilityId,
        // LifeChanged points to this payment via its cause. The journal
        // validates that exact debit before the cast, without a forward ID.
        payment: super::artifacts::cost::PrintedSymbolPayment,
    },
    ColoredLifeReductionPaid {
        spell: ObjectRef,
        actor: SeatId,
        ability: AbilityId,
        payments: Vec<super::actions::colored_life::Payment>,
    },
    StaticCastPaymentCommitted {
        spell: ObjectRef,
        actor: SeatId,
        ability: AbilityId,
        payments: Vec<super::artifacts::static_payment::StaticCastPayment>,
    },
    TemporaryGrantCopyDeclared {
        original: super::state::StackId,
        copy: super::state::StackId,
        controller: SeatId,
        source: ObjectRef,
        program: super::scheduler::ProgramRef,
        target: Target,
        activation: Option<EventId>,
    },
    TemporaryActivationGranted {
        recipient: ObjectRef,
        stack: super::state::StackId,
    },
    SpellModifiersGranted {
        stack: super::state::StackId,
        controller: SeatId,
        benefits: Vec<crate::game::artifacts::instruction::CastBenefit>,
    },
    OptionalHandRedrawDecision {
        stack: crate::game::state::StackId,
        path: crate::game::artifacts::instruction_path::InstructionPath,
        seat: SeatId,
        accepted: bool,
    },
    OptionalHandRedrawCommitted {
        stack: crate::game::state::StackId,
        path: crate::game::artifacts::instruction_path::InstructionPath,
    },
    SpellCast {
        seat: SeatId,
        source: ObjectRef,
        origin: Zone,
        ability: AbilityId,
        targets: Vec<Target>,
        spent: [u32; 6],
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        kicker_paid: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        warped: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        evoked: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        offering: Option<OfferingPayment>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        announced_x: Option<u32>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        addons: Vec<crate::game::artifacts::cost::DeclaredAddon>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        default_destination: Option<Zone>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        facts: Option<CharacteristicFacts>,
    },
    ZoneChanged {
        from: Option<ObjectRef>,
        origin: Zone,
        to: Option<ObjectRef>,
        destination: Zone,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry: Option<CharacteristicFacts>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        details: Option<ZoneDetails>,
    },
    UnlimitedHandSizeGranted { player: SeatId, timestamp: u64 },
    DieRolled {
        source: ObjectRef,
        stack: crate::game::state::StackId,
        roller: SeatId,
        sides: u8,
        result: u8,
    },
    Investigated { seat: SeatId },
    TokensCreated {
        creator: SeatId,
        turn_sequence: u64,
        objects: Vec<ObjectRef>,
    },
    UpkeepAnchored {
        active: SeatId,
        timestamp: u64,
        previous: Option<EventId>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        imported_previous_control_clock: Option<u64>,
        echo_eligible: Vec<ObjectRef>,
    },
    LibraryShuffled {
        owner: SeatId,
    },
    LibraryTopRevealed {
        owner: SeatId,
        object: ObjectRef,
        definition: crate::game::artifacts::CardId,
    },
    SelectedLibraryRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>,
    },
    ForetoldCardsRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>,
    },
    DisguiseRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>,
    },
    HandRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>,
    },
    CastCreatureRevealPaid {
        owner: SeatId,
        source: ObjectRef,
        ability: crate::game::artifacts::AbilityId,
        slot: crate::game::artifacts::cost::CostSlotId,
        object: ObjectRef,
        colorless: bool,
        power: Option<i32>,
        mana_value: u32,
    },
    HandLooked {
        viewer: SeatId,
        owner: SeatId,
        count: usize,
    },
    EffectDiscarded {
        actor: SeatId,
        owner: SeatId,
        members: Vec<EventId>,
    },
    FaceUpExiled {
        actor: SeatId,
        price: super::state::PermittedPlayPrice,
        issued_own_turn: u64,
        #[serde(default, skip_serializing_if = "super::state::PlayPermissionDuration::is_default")]
        duration: super::state::PlayPermissionDuration,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        issued_turn: Option<u64>,
        contents: Vec<ExileFace>,
    },
    /// Public only after payment and the in-place turn. The cause identifies
    /// the original manifest receipt on this exact battlefield incarnation.
    TurnedFaceUp {
        permanent: ObjectRef,
        controller: SeatId,
        facts: Box<CharacteristicFacts>,
        spent: [u32; 6],
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>,
    },
    ObjectManifested {
        object: ObjectRef,
        controller: SeatId,
    },
    AdditionalLandPlayGranted {
        seat: SeatId,
        turn: u64,
    },
    ZoneCohort {
        members: Vec<BoundMember>,
    },
    CardDrawn {
        seat: SeatId,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        facts: Option<DrawFacts>,
    },
    LifeChanged {
        seat: SeatId,
        delta: i32,
    },
    PlayerSpeedChanged {
        seat: SeatId,
        before: Option<u8>,
        after: u8,
    },
    LifeGained {
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
    },
    EntryLifePaid {
        seat: SeatId,
        amount: u32,
    },
    ActivationLifePaid {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        amount: u32,
    },
    LifeLost {
        seat: SeatId,
        amount: u32,
        source: DamageSource,
    },
    ControlChanged {
        permanent: ObjectRef,
        owner: SeatId,
        previous: SeatId,
        controller: SeatId,
    },
    PermanentPhased {
        active: SeatId,
        phased_in: Vec<ObjectRef>,
        phased_out: Vec<ObjectRef>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        enlisted_power: Vec<(ObjectRef, i32)>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        attached_damage_sources: Vec<DamageSource>,
    },
    AttackerBecameBlocked {
        attacker: ObjectRef,
        controller: SeatId,
        attached: Vec<ObjectRef>,
    },
    CreatureKept { seat: SeatId, creature: ObjectRef },
    /// A same-turn rule amendment with one exact battlefield incarnation exempted.
    LoneBlockerChosen { defender: SeatId, except: Option<ObjectRef>, turn: u64 },
    PermanentKeptByType {
        seat: SeatId,
        chooser: SeatId,
        permanent: ObjectRef,
        role: crate::game::artifacts::private_selection::KeepPermanentRole,
    },
    GoadDesignationCleared { permanent: ObjectRef },
    PermanentGoaded {
        permanent: ObjectRef,
        goader: SeatId,
        expiry: super::state::GoadExpiry,
    },
    Mutated {
        permanent: ObjectRef,
        merged_card: crate::game::artifacts::CardId,
    },
    /// CR 716.2a: emitted when a Class permanent's level advances to `level` (2 or 3).
    RoomUnlocked {
        permanent: ObjectRef,
        controller: SeatId,
        door: super::state::RoomDoor,
        unlocked_mask: u8,
    },
    ClassLevelChanged {
        permanent: ObjectRef,
        controller: SeatId,
        level: u8,
    },
    SoulbondPaired {
        first: ObjectRef,
        second: ObjectRef,
        controller: SeatId,
        pair: u64,
    },
    AttachmentChanged {
        source: ObjectRef,
        target: ObjectRef,
        previous: Option<ObjectRef>,
    },
    PlayerAttachmentChanged {
        source: ObjectRef,
        target: SeatId,
        previous: Option<SeatId>,
    },
    CounterRemoved {
        subject: ObjectRef,
        counter: String,
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        payment: Option<CounterPaymentCause>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        actor: Option<SeatId>,
    },
    CounterPlaced {
        subject: ObjectRef,
        counter: String,
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        actor: Option<SeatId>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        was_creature: Option<bool>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient_controller: Option<SeatId>,
    },
    Damage {
        source: DamageSource,
        target: DamageTarget,
        attempted: u32,
        dealt: u32,
        combat: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        assigned_target: Option<DamageTarget>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat_source: Option<CombatDamageSourceFacts>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        affected: Option<SeatId>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        equipment: Vec<crate::game::attachments::AttachedCombatObserver>,
    },
    /// Public characteristic count sealed immediately before a player left the game.
    DepartedPlayerArtifactCount { seat: SeatId, count: u32 },
    /// Exact attachments to the damaged creature when the causal damage was committed.
    EventObjectAttachmentObservers {
        creature: ObjectRef,
        providers: Vec<ObjectRef>,
    },
    DamageRecipientSoulbond {
        recipient: ObjectRef,
        partner: ObjectRef,
    },
    DamageRecipientAttachments {
        creature: ObjectRef,
        providers: Vec<ObjectRef>,
    },
    RegenerationShieldCreated {
        subject: ObjectRef,
        creator: SeatId,
        stack: crate::game::state::StackId,
        slot: u16,
        expires_in_turn: u64,
    },
    RegenerationSourceShieldCreated {
        subject: ObjectRef,
        creator: SeatId,
        stack: crate::game::state::StackId,
        expires_in_turn: u64,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        controlled_creature: Option<CharacteristicFacts>,
    },
    RegenerationApplied {
        subject: ObjectRef,
        shield: EventId,
        cause: DestructionCause,
        marked_damage: u32,
        deathtouch_damage: bool,
        removed_from_combat: bool,
    },
    UmbraArmorApplied {
        subject: ObjectRef,
        aura: ObjectRef,
        stamp: u64,
        cause: DestructionCause,
        marked_damage: u32,
        deathtouch_damage: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        aura_departure: Option<EventId>,
    },
    DamageReplaced {
        modifier: ModifierId,
        target: DamageTarget,
        previous_amount: u32,
        resulting_amount: u32,
    },
    DamagePrevented {
        modifier: ModifierId,
        target: DamageTarget,
        amount: u32,
    },
    /// CR 702.55: the card exiled by haunt and the exact creature it haunts.
    HauntLinked { exile: ObjectRef, haunted: ObjectRef, owner: SeatId, card: String, death: EventId },
    DelayedTriggerFired {
        trigger: DelayedTriggerId,
        controller: SeatId,
        clock: DelayClock,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        boundary: Option<EventId>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        referred: Vec<ObjectRef>,
    },
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventState {
    journal: Vec<Event>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    event_time: Option<event_time_index::EventTimeIndex>,
    #[serde(default, skip_serializing_if = "EventId::is_zero")]
    prefix_through: EventId,
    #[serde(default, skip_serializing_if = "DepartureHistory::is_empty")]
    departures: DepartureHistory,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    private_zone_links: std::collections::BTreeMap<EventId, departures::PrivateZoneLink>,
    #[serde(default, skip_serializing_if = "subscriptions::TriggerUsage::is_empty")]
    trigger_usage: subscriptions::TriggerUsage,
    #[serde(default, skip_serializing_if = "subscriptions::DrawHistory::is_empty")]
    draws: subscriptions::DrawHistory,
    #[serde(
        default,
        skip_serializing_if = "turn_occurrences::TurnOccurrences::is_empty"
    )]
    turn_occurrences: turn_occurrences::TurnOccurrences,
    damage: damage::ModifierState,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    life_gain_prohibition: Option<life_replacement::TurnGainProhibition>,
    #[serde(
        default,
        skip_serializing_if = "destruction_regeneration::RegenerationState::is_empty"
    )]
    regeneration: destruction_regeneration::RegenerationState,
    triggers: triggers::TriggerState,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    attack_departures: Vec<departures::LegacyAttackDeparture>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    damage_departures: Vec<departures::LegacyDamageDeparture>,
}

/// Uniquely owned history temporarily held by the state transaction.
/// The only permitted write here removes entries after a saved checkpoint.
pub(in crate::game) struct TransactionJournal {
    rows: Vec<Event>,
    time: Option<event_time_index::EventTimeIndex>,
    private_zone_links: std::collections::BTreeMap<EventId, departures::PrivateZoneLink>,
}

impl TransactionJournal {
    pub(in crate::game) fn len(&self) -> usize {
        self.rows.len()
    }

    pub(in crate::game) fn truncate(&mut self, committed_len: usize) {
        self.rows.truncate(committed_len);
        let tail = self.rows.last().map(|row| row.id);
        if let Some(time) = &mut self.time {
            time.truncate_after(tail);
        }
        if let Some(tail) = tail {
            if let Some(first_rejected) = tail.0.checked_add(1) {
                drop(self.private_zone_links.split_off(&EventId(first_rejected)));
            }
        } else {
            self.private_zone_links.clear();
        }
    }
}

impl EventState {
    /// Detach history so the transaction may stage the remaining state.
    /// The state with detached history must not be used for a rules read.
    pub(in crate::game) fn take_transaction_journal(&mut self) -> TransactionJournal {
        TransactionJournal {
            rows: std::mem::take(&mut self.journal),
            time: self.event_time.take(),
            private_zone_links: std::mem::take(&mut self.private_zone_links),
        }
    }

    /// Install the uniquely owned history into an empty transfer slot.
    pub(in crate::game) fn install_transaction_journal(&mut self, journal: TransactionJournal) {
        self.journal = journal.rows;
        self.event_time = journal.time;
        self.private_zone_links = journal.private_zone_links;
    }

    /// Install a verified external prefix before any native causal publication.
    /// Imported stock rows remain with the historical codec. Only real
    /// retained rows can supply a typed fact through event_at().
    pub fn install_verified_prefix(&mut self, through: EventId) -> Result<(), EventError> {
        if !self.journal.is_empty() || !self.prefix_through.is_zero() {
            return Err(EventError::Invalid(
                "event prefix must be restored before native publication",
            ));
        }
        self.prefix_through = through;
        Ok(())
    }

    pub(crate) fn normalize_legacy_departures(&mut self) -> Result<(), EventError> {
        self.departures.restore_legacy(
            std::mem::take(&mut self.attack_departures),
            std::mem::take(&mut self.damage_departures),
        )
    }
    /// Validate base receipts before admitting a restored native checkpoint.
    pub fn validate(&self) -> Result<(), EventError> {
        let mut renowned = std::collections::BTreeSet::new();
        for (index, event) in self.journal.iter().enumerate() {
            if let EventKind::DepartedPlayerArtifactCount { seat, .. } = event.kind
                && index.checked_sub(1).and_then(|i| self.journal.get(i)).is_none_or(|prior|
                    event.cause != Some(prior.id) || !matches!(prior.kind,
                        EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: actual }) if actual == seat))
            {
                return Err(EventError::Invalid("artifact count is not bound to its seat's elimination"));
            }
            if let EventKind::BecameRenowned { permanent } = &event.kind
                && (permanent.zone != Zone::Battlefield || !renowned.insert(permanent.reference))
            {
                return Err(EventError::Invalid("invalid or duplicate renown receipt"));
            }
            if self.prefix_through.0.checked_add(index as u64 + 1) != Some(event.id.0)
                || event
                    .cause
                    .is_some_and(|cause| cause.0 == 0 || cause >= event.id)
            {
                return Err(EventError::Invalid("journal is missing a causal event"));
            }
            if let EventKind::StateBased(crate::game::sba::SbaEvent::UnattachedAuraDeath { aura, host_death }) = event.kind {
                let valid = event.cause.is_some_and(|departure|
                    host_death < departure && history::event_at_rows(&self.journal, departure).is_some_and(|row|
                        matches!(row.kind, EventKind::ZoneChanged { from: Some(prior), origin: super::state::Zone::Battlefield,
                            destination: super::state::Zone::Graveyard, .. } if prior == aura)))
                    && history::event_at_rows(&self.journal, host_death).is_some_and(|row|
                        matches!(row.kind, EventKind::ZoneChanged { from: Some(host), .. }
                            if self.departures.at_event(host, host_death).is_some_and(|receipt|
                                receipt.left_battlefield_to_graveyard() && receipt.had_attachment(aura))));
                if !valid {
                    return Err(EventError::Invalid("Aura state-based receipt does not match its two departures"));
                }
            }
            if let EventKind::PermanentTransformed { before, after, from_face, to_face } = &event.kind
                && (before.reference != after.reference || before.controller != after.controller
                    || before.zone != Zone::Battlefield || after.zone != Zone::Battlefield
                    || from_face.toggled() != *to_face)
            {
                return Err(EventError::Invalid("malformed committed transformation"));
            }
            if matches!(event.kind, EventKind::SpellCast { evoked: true, origin, .. }
                if origin != Zone::Hand || self.event_time.is_none())
            {
                return Err(EventError::Invalid("Evoke requires a committed V6 hand cast"));
            }
            if let EventKind::SpellCast { offering: Some(proof), origin, .. } = &event.kind
                && (*origin != Zone::Hand || self.event_time.is_none()
                    || proof.departure.is_zero() || proof.departure >= event.id)
            {
                return Err(EventError::Invalid("Offering requires a committed hand cast and earlier sacrifice"));
            }
            if matches!(event.kind, EventKind::Damage { combat, combat_source: Some(_), .. }
                if !combat || self.event_time.is_none())
            {
                return Err(EventError::Invalid("combat damage source facts use the wrong event carrier"));
            }
            if matches!(event.kind, EventKind::Damage { assigned_target, .. }
                if assigned_target.is_some() != self.event_time.is_some())
            {
                return Err(EventError::Invalid("damage assignment facts use the wrong event carrier"));
            }
            if let EventKind::ZoneChanged { details: Some(details), destination, to, entry, .. } = &event.kind
                && details.entered_face_down
                && (self.event_time.is_none() || *destination != Zone::Battlefield
                    || !entry.as_ref().is_some_and(|facts| {
                        Some(facts.reference) == *to && facts.zone == Zone::Battlefield
                    }))
            {
                return Err(EventError::Invalid("invalid face-down arrival receipt"));
            }
            if let EventKind::ZoneChanged { details: Some(details), destination, to, entry, .. } = &event.kind
                && let Some(chosen) = &details.chosen_entry_type
                && (self.event_time.is_none() || *destination != Zone::Battlefield
                    || details.entered_face_down || !chosen_type::is_known(chosen)
                    || !entry.as_ref().is_some_and(|facts| Some(facts.reference) == *to))
            {
                return Err(EventError::Invalid("invalid chosen creature-type arrival receipt"));
            }
            if let EventKind::ZoneChanged { details, .. } = &event.kind
                && details.as_ref().and_then(|details| details.participants).is_some()
                    != self.event_time.is_some()
            {
                return Err(EventError::Invalid("zone participation facts use the wrong event carrier"));
            }
        }
        self.damage.validate()?;
        self.regeneration.validate(&self.journal)?;
        if self.event_time.is_none()
            && self.journal.iter().any(|row| matches!(&row.kind,
                EventKind::SpellCast { spent_sources, .. }
                    | EventKind::TurnedFaceUp { spent_sources, .. }
                    | EventKind::AbilityActivated { spent_sources, .. } if !spent_sources.is_empty()))
        {
            return Err(EventError::Invalid("final mana attribution requires current event history"));
        }
        if self.event_time.is_none() && self.journal.iter().any(|event| matches!(
            event.kind, EventKind::ManaProduced { treasure: true, .. }
                | EventKind::TriggeredManaProduced { treasure: true, .. }
        )) {
            return Err(EventError::Invalid("Treasure mana provenance requires the V6 event carrier"));
        }
        for (id, link) in &self.private_zone_links {
            if !history::event_at_rows(&self.journal, *id)
                .is_some_and(|event| link.validate_event(event))
            {
                return Err(EventError::Invalid(
                    "private movement has no sanitized committed event",
                ));
            }
        }
        self.departures
            .validate(&self.journal, &self.private_zone_links)?;
        self.draws.validate()?;
        if !self.attack_departures.is_empty() || !self.damage_departures.is_empty() {
            return Err(EventError::Invalid(
                "legacy departure receipts require normalization",
            ));
        }
        self.triggers.validate(self.last_event())
    }

    pub fn validate_timing(&self, committed_turn: u64) -> Result<(), EventError> {
        if self.damage.prevention_prohibited_turn.is_some_and(|turn| turn != committed_turn) {
            return Err(EventError::Invalid("damage prevention prohibition belongs to another turn"));
        }
        if self.life_gain_prohibition.as_ref().is_some_and(|rule| !rule.valid_for_turn(committed_turn)) {
            return Err(EventError::Invalid("malformed turn life gain prohibition"));
        }
        self.trigger_usage.validate(committed_turn)?;
        self.draws.validate_turn(committed_turn)?;
        self.regeneration.validate_turn(committed_turn)
    }

    pub fn validate_catalog(&self, catalog: &Catalog) -> Result<(), EventError> {
        if catalog.schema_version() < 6 && (self.damage.prevention_prohibited_turn.is_some()
            || self.life_gain_prohibition.is_some()
            || self.event_time.is_some()
            || self.journal.iter().any(|event| matches!(event.kind,
                EventKind::PermanentPhased { .. } | EventKind::PermanentGoaded { .. }
                    | EventKind::CreatureKept { .. } | EventKind::LoneBlockerChosen { .. }
                    | EventKind::PermanentKeptByType { .. }
                    | EventKind::AttackerBecameBlocked { .. }
                    | EventKind::SoulbondPaired { .. } | EventKind::TargetsAnnounced { .. }
                    | EventKind::Exploited { .. }
                    | EventKind::BecameMonstrous { .. }
                    | EventKind::BecameRenowned { .. }
                    | EventKind::PermanentTransformed { .. }
                    | EventKind::TurnedFaceUp { .. }
                    | EventKind::ClassLevelChanged { .. }
                    | EventKind::RoomUnlocked { .. }
                    | EventKind::StaticCastPaymentCommitted { .. }
                    | EventKind::ColoredLifeReductionPaid { .. }
                    | EventKind::PrintedManaSymbolPaid { .. }
                    | EventKind::OptionalHandRedrawDecision { .. }
                    | EventKind::OptionalHandRedrawCommitted { .. }
                    | EventKind::AbilityActivated { payer_cost: Some(_), .. }
                    | EventKind::AbilityActivated { waterbend: Some(_), .. }
                    | EventKind::AbilityActivated { loyalty_x: Some(_), .. }
                    | EventKind::AbilityActivated { channel_x: Some(_), .. }
                    | EventKind::AbilityActivated { equipment_attachment: Some(_), .. }
                    | EventKind::PermanentExerted { .. })))
        {
            return Err(EventError::Invalid("event time index requires the V6 carrier"));
        }
        let mut lone_blocker_casts = std::collections::BTreeSet::new();
        let mut observed_turn = None;
        for event in &self.journal {
            if let EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan { number, .. }) =
                &event.kind
            {
                observed_turn = Some(*number);
            }
            if let EventKind::LoneBlockerChosen { defender, turn, .. } = event.kind {
                let anchor = event.cause.filter(|cause| *cause < event.id)
                    .ok_or(EventError::Invalid("Lone blocker lacks its resolving cast"))?;
                let source = self.journal.iter().find(|row| row.id == anchor);
                let exact = matches!(source.map(|row| &row.kind), Some(EventKind::Scheduler(
                    crate::game::scheduler::SchedulerEvent::StackAdded {
                        controller, disclosure: Some(disclosure), ..
                    })) if *controller != defender && disclosure.program.ability.as_deref()
                        .and_then(|id| catalog.ability(id)).is_some_and(|ability|
                            matches!(ability.instructions.as_slice(), [crate::game::artifacts::Operation::ChoosePublicObject {
                                choice: crate::game::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
                            }])));
                if !exact || observed_turn.is_some_and(|current| current != turn)
                    || !lone_blocker_casts.insert(anchor)
                {
                    return Err(EventError::Invalid("Lone blocker changed its cast or turn"));
                }
            }
            if let EventKind::AbilityActivated { ability, equipment_attachment, .. } = &event.kind {
                let needs_snapshot = catalog.ability(ability).is_some_and(|definition| matches!(
                    definition.instructions.as_slice(),
                    [crate::game::artifacts::Operation::PhaseOutEquippedCreature],
                ));
                if equipment_attachment.is_some() != needs_snapshot {
                    return Err(EventError::Invalid("activation attachment snapshot differs from its admitted ability"));
                }
            }
        }
        if catalog.schema_version() < 5 && !self.private_zone_links.is_empty() {
            return Err(EventError::Invalid(
                "private movement receipts require the V5 carrier",
            ));
        }
        for (index, event) in self.journal.iter().enumerate() {
            let EventKind::ManaProduced { seat, source, ability, .. } = &event.kind else { continue; };
            let needs_exert = catalog.ability(ability).is_some_and(|definition|
                matches!(&definition.kind, crate::game::artifacts::AbilityKind::Activated { activation }
                    if activation.requirements.mana_aftermath == Some(
                        crate::game::artifacts::activation_requirements::ManaAftermath::ExertSource)));
            if !needs_exert {
                continue;
            }
            let Some(tap) = event.cause else {
                return Err(EventError::Invalid("exert mana lacks its original tap receipt"));
            };
            let Some(tap_record) = history::event_at_rows(&self.journal, tap) else {
                if tap <= self.prefix_through { continue; }
                return Err(EventError::Invalid("exert mana lost its exact tap"));
            };
            if !matches!(&tap_record.kind, EventKind::TapChanged { before, tapped:true, .. }
                if before.reference == *source && before.controller == *seat)
                || self.journal[..index].iter().rev().take_while(|row| row.id > tap).filter(|row|
                    matches!(&row.kind, EventKind::PermanentExerted { permanent, controller, linked_program }
                        if permanent == source && controller == seat && linked_program == ability)).count() != 1
            {
                return Err(EventError::Invalid("exert mana lacks its single original exert payment"));
            }
        }
        occurrences::validate_soulbond_pair_events(&self.journal, catalog)?;
        destruction_regeneration::validate_source_regeneration_receipts(&self.journal, catalog)?;
        self.triggers.validate_catalog(catalog)
    }

    fn last_event(&self) -> EventId {
        self.journal
            .last()
            .map_or(self.prefix_through, |event| event.id)
    }

    fn append_at(&mut self, cause: Option<EventId>, kind: EventKind, time: Option<EventTimeStamp>) -> Result<EventId, EventError> {
        let previous = self.last_event();
        if cause.is_some_and(|cause| cause.0 == 0 || cause > previous) {
            return Err(EventError::Invalid("event cause is absent"));
        }
        let id = EventId(
            previous
                .0
                .checked_add(1)
                .ok_or(EventError::Invalid("event ID exhausted"))?,
        );
        match (&mut self.event_time, time) {
            (Some(index), Some(time)) => index.append(id, time)?,
            (None, None) => {},
            _ => return Err(EventError::Invalid("committed event lacks its authorized timing scope")),
        }
        self.journal.push(Event { id, cause, kind });
        Ok(id)
    }

    #[cfg(test)]
    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        self.append_at(cause, kind, None)
    }
}

/// Opt in only a newly authorized V6 lineage, before any raw native emit.
pub(crate) fn enable_event_time(state: &mut State) -> Result<(), EventError> {
    if !state.events.journal.is_empty() || !state.events.prefix_through.is_zero()
        || state.events.event_time.is_some() {
        return Err(EventError::Invalid("event time starts before a new native journal"));
    }
    state.events.event_time = Some(event_time_index::EventTimeIndex::start());
    Ok(())
}

pub fn event_time(state: &State, event: EventId) -> Option<EventTimeStamp> {
    event_at(state, event)?;
    state.events.event_time.as_ref()?.time(event)
}

pub(crate) fn has_event_time(state: &State) -> bool {
    state.events.event_time.is_some()
}

pub(crate) fn validate_event_time(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    let Some(index) = &state.events.event_time else { return Ok(()); };
    let actual = &state.events.journal;
    let bounds = actual.first().zip(actual.last()).map(|(first, last)| (first.id, last.id));
    index.validate(bounds, state.revision(), state.turn_sequence(), state.players().len())?;
    crate::game::actions::graveyard_flashback::validate_history(state, catalog)?;
    triggers::validate_saga_cast_rider_history(state, catalog)?;
    event_context::validate_untap_phasing_receipts(state, catalog)
}

pub(crate) fn validate_turn_occurrences(state: &State) -> Result<(), EventError> {
    state.events.turn_occurrences.validate(state)?;
    if let Some(time) = &state.events.event_time {
        time.validate_journal(&state.events.journal, state.scheduler.step_occurrence)?;
        event_context::validate_dealer_attachment_receipts(state)?;
        event_context::validate_damage_soulbond_receipts(state)?;
        event_context::validate_zone_participants(state)?;
        draw_progress::validate_draw_history(state)?;
        damage::validate_damage_outcomes(state)?;
        triggers::validate_delayed_firings(state)?;
        occurrences::validate_target_announcements(state)?;
        mana_production::validate_final_mana_history(state)?;
    }
    Ok(())
}

/// Commander color identity uses designated physical cards and their original
/// Oracle definitions, regardless of the commanders' current zones or control.
pub(crate) fn commander_identity_life_due(
    state: &State, catalog: &super::artifacts::Catalog, seat: SeatId,
) -> Result<u32, EventError> {
    let mut colors = [false; 5];
    for card in state.cards().filter(|card| card.commander.is_some() && card.owner == seat) {
        let definition = catalog.card(&card.definition)
            .ok_or(EventError::Invalid("commander definition is absent from the catalog"))?;
        for color in &definition.color_identity {
            if let Some(seen) = colors.get_mut(color.index()) {
                *seen = true;
            }
        }
    }
    Ok(colors.into_iter().map(u32::from).sum())
}

/// Validate against the private departure ledger without copying hand or
/// library identities into the activation announcement.
pub(crate) fn validate_payer_cost(
    state: &State, catalog: &super::artifacts::Catalog, activation: &Event,
    price: Option<super::artifacts::activation_requirements::ActivationSourcePayment>,
    chosen_color_mana_price: bool,
) -> Result<(), EventError> {
    use super::artifacts::activation_requirements::{ActivationSourcePayment as Price, PayerCostReceipt as Paid};
    use super::artifacts::cost::CostSlotId;
    let EventKind::AbilityActivated { seat, source, ability, payer_cost, spent, .. } = &activation.kind else {
        return Err(EventError::Invalid("activation cost lacks an announcement"));
    };
    let invalid = || EventError::Invalid("activation price differs from committed events");
    if chosen_color_mana_price {
        let Some(Paid::SourceChosenColorMana { color }) = *payer_cost else {
            return Err(invalid());
        };
        if price.is_some() || color == super::artifacts::ManaColor::Colorless
            || spent.iter().enumerate().any(|(index, amount)| index != color.index() && *amount != 0)
            || state.object(*source).is_ok_and(|card| card.zone == Zone::Battlefield
                && !card.phased_out && state.chosen_color(*source) != Some(color))
        {
            return Err(invalid());
        }
        return Ok(());
    }
    let fresh = |id: EventId| {
        id < activation.id && !journal(state).iter().rev().filter(|row|row.id < activation.id)
            .take_while(|row| row.id > id)
            .any(|row| matches!(&row.kind, EventKind::AbilityActivated { .. }))
    };
    match (price, *payer_cost) {
        (Some(Price::DiscardHand), Some(Paid::DiscardHand { count:0, batch:None })) => {}
        (Some(Price::DiscardHand), Some(Paid::DiscardHand { count, batch:Some(id) })) => {
            let EventKind::EffectDiscarded { actor, owner, members } =
                &event_at(state,id).ok_or_else(invalid)?.kind else { return Err(invalid()) };
            if !fresh(id) || actor != seat || owner != seat || count == 0 || members.len() != usize::from(count) {
                return Err(invalid());
            }
            let mut ordinals = std::collections::BTreeSet::new();
            for &member in members {
                let receipt = state.events.departures.discard_member(member).ok_or_else(invalid)?;
                let DepartureCause::SelectedPaidCost { payer, ability: name, cost_slot, occurrence,
                    operation: PaidDepartureKind::Discard } = &receipt.cause else { return Err(invalid()) };
                if member >= id || !fresh(member) || payer != seat || name != ability || *cost_slot != CostSlotId::DISCARD_HAND
                    || *occurrence >= count || !ordinals.insert(*occurrence)
                    || receipt.before.origin != Zone::Hand || receipt.before.owner != *seat
                {
                    return Err(invalid());
                }
            }
        }
        (Some(Price::MillOne), Some(Paid::MillOne { action })) => {
            let record = event_at(state,action).ok_or_else(invalid)?;
            let EventKind::LibraryAction { actor,owner,action:LibraryActionKind::Mill { requested:1, milled } } =
                &record.kind else { return Err(invalid()) };
            let cause = record.cause.ok_or_else(invalid)?;
            let EventKind::ZoneChanged { origin:Zone::Library,destination,details:Some(details),.. } =
                &event_at(state,cause).ok_or_else(invalid)?.kind else { return Err(invalid()) };
            if !fresh(action) || !fresh(cause) || cause >= action || actor != seat || owner != seat
                || *milled != u32::from(*destination == Zone::Graveyard)
                || details.milled != (*milled == 1)
                || details.participants.as_ref().is_none_or(|p| p.owner != *seat)
            {
                return Err(invalid());
            }
        }
        (Some(Price::CommanderIdentityLife), Some(Paid::CommanderIdentityLife { amount, paid })) => {
            if amount != commander_identity_life_due(state, catalog, *seat)? {
                return Err(invalid());
            }
            match paid {
                None if amount == 0 => {}
                Some(id) if fresh(id) && amount > 0 && matches!(event_at(state,id).map(|row| &row.kind),
                    Some(EventKind::ActivationLifePaid { seat:actor,source:object,ability:name,amount: actual })
                        if actor == seat && object == source && name == ability && *actual == amount) => {}
                _ => return Err(invalid()),
            }
        }
        (Some(Price::HalfLifeUp), Some(Paid::HalfLifeUp { basis, paid })) => {
            let due = Price::half_life_up(basis);
            match paid {
                None if due == 0 => {}
                Some(id) if fresh(id) && due > 0 && matches!(event_at(state,id).map(|row| &row.kind),
                    Some(EventKind::ActivationLifePaid { seat:actor,source:object,ability:name,amount })
                        if actor == seat && object == source && name == ability && *amount == due) => {}
                _ => return Err(invalid()),
            }
        }
        // Source counter placement is bound to the announcement by the paid continuation.
        (None | Some(Price::ReturnToOwnerHand | Price::Exert | Price::PlaceMinusOneMinusOne), None) => {}
        _ => return Err(invalid()),
    }
    Ok(())
}

/// Sum committed damage dealt to the player, including damage that changed
/// counters instead of life. Attempted, prevented and redirected-away damage
/// do not contribute.
pub(crate) fn damage_received_in_turn_rows<'a>(
    rows: impl IntoIterator<Item = &'a Event>,
    controller: SeatId,
) -> Result<i64, EventError> {
    rows.into_iter().filter_map(|row| match &row.kind {
        EventKind::Damage { target: DamageTarget::Player(seat), dealt, .. } if *seat == controller =>
            Some(i64::from(*dealt)),
        _ => None,
    }).try_fold(0i64, |total, amount| total.checked_add(amount)
        .ok_or(EventError::Invalid("damage received total overflow")))
}

pub(super) fn enchantment_return_authorized(
    state: &State,
    catalog: &super::artifacts::Catalog,
    discovery: Option<EventId>,
    death: EventId,
    graveyard: super::state::ObjectRef,
) -> bool {
    let Some(discovered) = discovery.and_then(|id| event_at(state, id)) else { return false };
    let EventKind::TriggerDiscovered { occurrence } = &discovered.kind else { return false };
    let TriggerContext::SubscribedZone { subject, event } = occurrence.context else { return false };
    if event != death || occurrence.cause != death || discovered.cause != Some(death)
        || occurrence.discovery != Some(discovered.id) || occurrence.source != Some(subject)
    {
        return false;
    }
    catalog.card(&occurrence.card).is_some_and(|card|
        card.all_face_abilities().any(|ability| ability.id == occurrence.ability
            && matches!(ability.instructions.as_slice(),
                [crate::game::artifacts::instruction::Operation::ReanimateContextCardLki {
                    controller: crate::game::artifacts::instruction::ReanimateReturnController::ContextOwner,
                    tapped: false, return_as_enchantment: true, transformed_entry: false, entry_counter: None,
                }])))
        && departure(state, subject).is_some_and(|receipt|
            receipt.event == death && receipt.arrival == graveyard && receipt.left_battlefield_to_graveyard()
                && receipt.before.is_physical_card() && receipt.effective().is_some_and(|facts|
                    facts.has_type(super::artifacts::CardType::Creature)))
}

pub fn journal(state: &State) -> &[Event] {
    &state.events.journal
}

pub fn tail(state: &State) -> EventId {
    state.events.last_event()
}

pub(crate) fn miracle_waiting_for(state: &State, catalog: &Catalog, source: ObjectRef) -> bool {
    state.events.triggers.waiting()
        .chain(crate::game::scheduler::pending_trigger_frames(state))
        .any(|trigger| trigger.source == Some(source)
            && crate::game::scheduler::miracle::permission(catalog, &trigger.card)
                .is_some_and(|ability| ability.id == trigger.ability)
            && crate::game::scheduler::miracle::revealed(
                state, trigger.controller, source, &trigger.card, trigger.cause,
            ))
}

pub(crate) fn last_event_id(state: &State) -> Option<EventId> {
    let id = state.events.last_event();
    (id.0 != 0).then_some(id)
}

pub(crate) fn damage_dealer_attachment_observed(
    state: &State, event: EventId, creature: ObjectRef, provider: ObjectRef,
) -> bool {
    events_after(state, event).iter().any(|row| matches!(&row.kind,
        EventKind::EventObjectAttachmentObservers { creature: host, providers }
            if row.cause == Some(event) && *host == creature && providers.contains(&provider)))
}

pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let events = journal(state);
    &events[events.partition_point(|event| event.id <= cursor)..]
}

pub fn emit(state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
    let time = state.events.event_time.as_ref().map(|_| EventTimeStamp::capture(state));
    state.events.append_at(None, kind, time)
}

/// Disclose foretold identities at departure or after a terminal result.
pub(crate) fn reveal_foretold_cards(
    state: &mut State,
    departing: Option<&[SeatId]>,
) -> Result<(), EventError> {
    if departing.is_none() && state.result().is_none() {
        return Err(EventError::Invalid("foretell disclosure requires a terminal result"));
    }
    let mut revealed = std::collections::BTreeMap::<SeatId, Vec<ExileFace>>::new();
    for designation in state.hand_special_exile_actions() {
        if designation.kind != crate::game::state::ExileDesignationKind::Foretell
            || departing.is_some_and(|seats| !seats.contains(&designation.actor))
        {
            continue;
        }
        let card = state.object(designation.object)?;
        revealed.entry(designation.actor).or_default().push(ExileFace {
            object: designation.object,
            definition: card.definition.clone(),
        });
    }
    for (owner, contents) in revealed {
        emit(state, EventKind::ForetoldCardsRevealed { owner, contents })?;
    }
    Ok(())
}

pub(crate) fn publish_hand_exile_action(
    state: &mut State,
    movement: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    mana_production::validate_final_action_mana(state, &kind)?;
    emit_caused(state, movement, kind)
}

pub(crate) fn cascade_grant_source_at(
    state: &State, event: EventId, object: ObjectRef,
) -> Option<(Zone, SeatId)> {
    history::crime_object_at(state, event, object)
}

pub(crate) fn retarget_controller_witness(
    state: &State, event: EventId, object: ObjectRef, controller: SeatId,
) -> bool {
    history::crime_object_at(state, event, object)
        .is_some_and(|role| role == (Zone::Battlefield, controller))
}

pub fn emit_caused(
    state: &mut State,
    cause: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    let time = state.events.event_time.as_ref().map(|_| EventTimeStamp::capture(state));
    state.events.append_at(Some(cause), kind, time)
}

#[cfg(test)]
mod transaction_tests {
    use super::*;

    #[test]
    fn transferred_journal_rolls_back_its_suffix_and_preserves_causal_history() {
        let mut original = EventState::default();
        let start = original
            .append(
                None,
                EventKind::CardDrawn {
                    seat: SeatId(0),
                    facts: None,
                },
            )
            .unwrap();
        let cause = original
            .append(
                Some(start),
                EventKind::LifeChanged {
                    seat: SeatId(0),
                    delta: 2,
                },
            )
            .unwrap();
        let sibling = original.clone();
        let before = serde_json::to_vec(&original).unwrap();
        let prefix_allocation = original.journal.as_ptr();

        let journal = original.take_transaction_journal();
        let committed_len = journal.len();
        let mut staged = original.clone();
        staged.install_transaction_journal(journal);
        assert_eq!(staged.journal.as_ptr(), prefix_allocation);
        assert_eq!(staged.journal, sibling.journal);

        let rejected = staged
            .append(
                Some(cause),
                EventKind::CardDrawn {
                    seat: SeatId(1),
                    facts: None,
                },
            )
            .unwrap();
        let mut journal = staged.take_transaction_journal();
        journal.truncate(committed_len);
        original.install_transaction_journal(journal);
        assert_eq!(serde_json::to_vec(&original).unwrap(), before);
        original.validate().unwrap();

        let accepted = original
            .append(
                Some(cause),
                EventKind::LifeChanged {
                    seat: SeatId(1),
                    delta: 1,
                },
            )
            .unwrap();
        assert_eq!(accepted, rejected);
        assert_eq!(original.journal[..committed_len], sibling.journal);
        assert_eq!(original.journal.last().unwrap().cause, Some(cause));
        assert_eq!(sibling.last_event(), cause);
        assert_eq!(serde_json::to_vec(&sibling).unwrap(), before);
        original.validate().unwrap();
    }

    #[test]
    fn class_level_changed_event_kind_serde_roundtrip() {
        let event = EventKind::ClassLevelChanged {
            permanent: ObjectRef {
                id: crate::game::state::ObjectId(11),
                incarnation: 3,
            },
            controller: SeatId(0),
            level: 2,
        };
        let encoded = serde_json::to_string(&event).expect("serialize class level event");
        assert!(encoded.contains("\"kind\":\"class_level_changed\""));
        assert!(encoded.contains("\"level\":2"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize class level event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn mutated_event_kind_serde_roundtrip() {
        let event = EventKind::Mutated {
            permanent: ObjectRef {
                id: crate::game::state::ObjectId(7),
                incarnation: 2,
            },
            merged_card: "card-gemrazer".to_string(),
        };
        let encoded = serde_json::to_string(&event).expect("serialize mutated event");
        assert!(encoded.contains("\"kind\":\"mutated\""));
        assert!(encoded.contains("\"merged_card\":\"card-gemrazer\""));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize mutated event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn exploited_event_kind_serde_roundtrip() {
        let event = EventKind::Exploited {
            source: ObjectRef {
                id: crate::game::state::ObjectId(3),
                incarnation: 1,
            },
            sacrificed: ObjectRef {
                id: crate::game::state::ObjectId(4),
                incarnation: 1,
            },
            controller: SeatId(0),
            zone_event: EventId(9),
        };
        let encoded = serde_json::to_string(&event).expect("serialize exploited event");
        assert!(encoded.contains("\"kind\":\"exploited\""));
        assert!(encoded.contains("\"zone_event\":9"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize exploited event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn became_monstrous_event_kind_serde_roundtrip() {
        let event = EventKind::BecameMonstrous {
            permanent: ObjectRef {
                id: crate::game::state::ObjectId(5),
                incarnation: 2,
            },
            controller: SeatId(1),
            amount: 3,
        };
        let encoded = serde_json::to_string(&event).expect("serialize became_monstrous event");
        assert!(encoded.contains("\"kind\":\"became_monstrous\""));
        assert!(encoded.contains("\"amount\":3"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize became_monstrous event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn waterbend_announcement_is_optional_and_preserves_the_locked_price() {
        let mut event = EventKind::AbilityActivated {
            equipment_attachment: None,
                permanent_types: Vec::new(), payer_cost: None,
            seat: SeatId(0),
            source: ObjectRef { id: crate::game::state::ObjectId(7), incarnation: 1 },
            ability: "card:activate:one".into(),
            targets: vec![],
            spent: [0; 6],
            spent_sources: vec![],
            waterbend: None, loyalty_x: None, channel_x: None,
        };
        let legacy = serde_json::to_string(&event).unwrap();
        assert!(!legacy.contains("waterbend"));
        assert!(!legacy.contains("permanent_types"));
        assert_eq!(serde_json::from_str::<EventKind>(&legacy).unwrap(), event);
        let EventKind::AbilityActivated { waterbend, source, .. } = &mut event else { unreachable!() };
        *waterbend = Some(crate::game::artifacts::cost::WaterbendPayment {
            adjusted_generic: 1,
            taps: vec![(*source, EventId(3))],
        });
        let encoded = serde_json::to_string(&event).unwrap();
        assert_eq!(serde_json::from_str::<EventKind>(&encoded).unwrap(), event);
        assert_ne!(serde_json::from_str::<EventKind>(&legacy).unwrap(), event);
    }

    #[test]
    fn permanent_exerted_event_kind_serde_roundtrip() {
        let event = EventKind::PermanentExerted {
            permanent: ObjectRef {
                id: crate::game::state::ObjectId(7),
                incarnation: 1,
            },
            controller: SeatId(0),
            linked_program: "04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2".to_owned(),
        };
        let encoded = serde_json::to_string(&event).expect("serialize permanent_exerted event");
        assert!(encoded.contains("\"kind\":\"permanent_exerted\""));
        assert!(encoded.contains("04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize permanent_exerted event");
        assert_eq!(decoded, event);
    }
}
