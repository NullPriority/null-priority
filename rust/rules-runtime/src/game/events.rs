#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub(crate) use self::damage::DamageProtectionFactsExt;
pub use self::damage::SourceColorsExt;
pub(crate) use self::damage::DamageSourceExt;
pub(crate) use self::damage::NewDamageModifierExt;
pub(crate) use self::damage::ModifierStateExt;
pub(crate) use self::damage::DamageContinuationExt;
pub(crate) use self::damage::DamageBasisExt;
pub(crate) use self::departures::PrivateZoneLinkExt;
pub(crate) use self::departures::ZoneDepartureDeparturesExt;
pub(crate) use self::departures::DepartureReceiptExt;
pub(crate) use self::departures::DepartureRowExt;
pub(crate) use self::departures::DepartureHistoryExt;
pub(crate) use self::destruction_regeneration::DestructionCauseExt;
pub(crate) use self::destruction_regeneration::RegenerationStateExt;
pub(crate) use self::destruction_regeneration::DestructionContinuationExt;
pub(crate) use self::entry_precommit::PaidEntryHasteExt;
pub(crate) use self::entry_precommit::EntryPlanExt;
pub(crate) use self::event_time_index::TimeKeyExt;
pub(crate) use self::event_time_index::EventTimeIndexExt;
pub(crate) use self::library_disclosure::LibraryRevealReceiptExt;
pub(crate) use self::library_results::LibraryActionKindExt;
pub(crate) use self::life_replacement::TurnGainProhibitionExt;
pub(crate) use self::modifiers::CatalogModifierExt;
pub(crate) use self::modifiers::ScopedPreventionRuleExt;
pub(crate) use self::occurrences::TriggerContextExt;
pub(crate) use self::replacement_order::EventPathExt;
pub(crate) use self::subscriptions::ZoneDetailsSubscriptionsExt;
pub(crate) use self::subscriptions::TriggerUsageExt;
pub(crate) use self::subscriptions::DrawHistoryExt;
pub(crate) use self::triggers::TriggerStateExt;
pub(crate) use self::turn_occurrences::TurnOccurrencesExt;
pub(crate) use self::zone::ZoneProposalExt;
pub(crate) use self::zone::ZoneChoiceKindExt;
pub(crate) use self::zone::ZoneDepartureZoneExt;
pub(crate) use self::zone::ZoneBasisExt;
pub(crate) use self::zone::ZoneContinuationExt;
pub(crate) use self::zone::ZoneOptionsExt;
pub(crate) use self::zone::EventKindExt;
pub(crate) use self::zone::ZoneDetailsZoneExt;

pub use np_rules_state_data::events::{ActivationAttachmentSnapshot, Event, OfferingPayment, EventKind, EventState};

use super::artifacts::{AbilityId, Catalog, ManaColor};
use super::layers::CharacteristicFacts;
use super::scheduler::SchedulerEvent;
use super::state::{ObjectRef, SeatId, State, StateError, Zone};
use super::wire::Target;
use serde::{Deserialize, Serialize};

mod board_mana;
mod combat_observers;
pub(crate) mod chosen_type;
pub use subscriptions::ChosenTypeEntryRecipient;
pub use draw_progress::DrawReplacementSpecRuntime;
pub use tap::TapManaScopeRuntime;
pub(crate) mod committed_tokens;
pub(crate) mod host_core;
pub(crate) mod host_domains;
pub(crate) mod host_occurrences;
pub(crate) mod host_zones;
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
pub(crate) use mana_production::{exact_mana_cost_payment, mana_modes, prepare_mana_production_with_paid};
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

pub(crate) use np_rules_events_core::mana_added_by_ability_this_turn;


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
    authorize_resolving_exile_cast, commit_effect_sacrifices,
    enter_face_down, ResolvedZoneMoves, commit_permitted_zone_change, commit_stack_spell_zone,
    commit_stack_spell_zone_with_attachment,
    move_stack_spell_zone_positioned,
    validate_permitted_zone_arrival, commit_hand_special_exile, place_disguised_spell, resolve_disguised_spell,
};

pub(crate) use np_rules_events_core::historical_battlefield_control;
pub use np_game_types::error::EventError;
pub use np_game_types::identity::EventId;

pub(in crate::game) use np_rules_events_core::TransactionJournal;

pub trait EventStateExt: Sized {
    fn take_transaction_journal(&mut self) -> TransactionJournal;
    fn install_transaction_journal(&mut self, journal: TransactionJournal);
    fn install_verified_prefix(&mut self, through: EventId) -> Result<(), EventError>;
    fn normalize_legacy_departures(&mut self) -> Result<(), EventError>;
    fn validate(&self) -> Result<(), EventError>;
    fn validate_timing(&self, committed_turn: u64) -> Result<(), EventError>;
    fn validate_catalog(&self, catalog: &Catalog) -> Result<(), EventError>;
    fn last_event(&self) -> EventId;
    fn append_at(&mut self, cause: Option<EventId>, kind: EventKind, time: Option<EventTimeStamp>) -> Result<EventId, EventError>;
    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError>;
}

impl EventStateExt for EventState {
    fn take_transaction_journal(&mut self) -> TransactionJournal {
        np_rules_events_core::EventStateExt::take_transaction_journal(self)
    }
    fn install_transaction_journal(&mut self, journal: TransactionJournal) {
        np_rules_events_core::EventStateExt::install_transaction_journal(self, journal)
    }
    fn install_verified_prefix(&mut self, through: EventId) -> Result<(), EventError> {
        np_rules_events_core::EventStateExt::install_verified_prefix(self, through)
    }
    fn normalize_legacy_departures(&mut self) -> Result<(), EventError> {
        np_rules_events_core::EventStateExt::normalize_legacy_departures(self, &host_core::RuntimeEventsCoreHost)
    }
    fn validate(&self) -> Result<(), EventError> {
        np_rules_events_core::EventStateExt::validate(self, &host_core::RuntimeEventsCoreHost)
    }
    fn validate_timing(&self, committed_turn: u64) -> Result<(), EventError> {
        np_rules_events_core::EventStateExt::validate_timing(self, &host_core::RuntimeEventsCoreHost, committed_turn)
    }
    fn validate_catalog(&self, catalog: &Catalog) -> Result<(), EventError> {
        np_rules_events_core::EventStateExt::validate_catalog(self, &host_core::RuntimeEventsCoreHost, catalog)
    }
    fn last_event(&self) -> EventId {
        np_rules_events_core::EventStateExt::last_event(self)
    }
    fn append_at(&mut self, cause: Option<EventId>, kind: EventKind, time: Option<EventTimeStamp>) -> Result<EventId, EventError> {
        np_rules_events_core::EventStateExt::append_at(self, cause, kind, time)
    }
    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        np_rules_events_core::EventStateExt::append(self, cause, kind)
    }
}

pub use np_rules_events_core::{event_time, events_after, journal, tail};
pub(crate) use np_rules_events_core::{
    cascade_grant_source_at, commander_identity_life_due, damage_dealer_attachment_observed,
    damage_received_in_turn_rows, emit, emit_caused, enable_event_time,
    has_event_time, last_event_id, retarget_controller_witness, reveal_foretold_cards,
    validate_payer_cost,
};

pub(crate) fn validate_event_time(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    np_rules_events_core::validate_event_time(&host_core::RuntimeEventsCoreHost, state, catalog)
}

pub(crate) fn validate_turn_occurrences(state: &State) -> Result<(), EventError> {
    np_rules_events_core::validate_turn_occurrences(&host_core::RuntimeEventsCoreHost, state)
}

pub(super) fn enchantment_return_authorized(
    state: &State,
    catalog: &super::artifacts::Catalog,
    discovery: Option<EventId>,
    death: EventId,
    graveyard: super::state::ObjectRef,
) -> bool {
    np_rules_events_core::enchantment_return_authorized(
        &host_core::RuntimeEventsCoreHost,
        state,
        catalog,
        discovery,
        death,
        graveyard,
    )
}

pub(crate) fn miracle_waiting_for(state: &State, catalog: &Catalog, source: ObjectRef) -> bool {
    np_rules_events_core::miracle_waiting_for(&host_core::RuntimeEventsCoreHost, state, catalog, source)
}

pub(crate) fn publish_hand_exile_action(
    state: &mut State,
    movement: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    np_rules_events_core::publish_hand_exile_action(&host_core::RuntimeEventsCoreHost, state, movement, kind)
}

#[cfg(test)]
mod transaction_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
