//! Internal event, combat, and attachment forwarding shim delegating directly
//! to `np-rules-events-*` and `np-rules-combat` via the sub-host getters on
//! [`crate::EffectsFlowCallbacks`].

#![allow(unused_imports, dead_code, unused_mut, clippy::all)]

use std::collections::BTreeMap;

use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::entry::EntryRule;
use np_card_program::artifacts::instruction::{DelayedFixedObjectAction, ReanimateDelayedDeparture};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{AbilityId, CardId, CounterKind, ManaBundle, ManaColor, ManaRetention, ObjectPredicate};
pub(crate) use np_card_program::event_spec::DrawReplacementSpec;
use np_rules_combat::attachments::{AuraEntry, AuraEntryProgress, AuraPlacement, PreparedAuraAttachment};
use np_rules_combat::combat::{AttackRecipient, CombatEvent, EnteringAttack};
use np_rules_combat::combat::attack_obligations::BlockingRequirement;
pub(crate) use np_rules_events_core::host::DelayedRegistration;
pub(crate) use np_rules_events_core::subscriptions::DrawMode;
pub(crate) use np_rules_events_domains::counters::{
    CounterAmountUpdate, CounterDirection, CounterReceipt, PreparedCounters, ResolvedCounterLeg,
};
pub(crate) use np_rules_events_domains::damage::{DamageDraft, DamageProgress};
pub(crate) use np_rules_events_domains::draw_progress::{
    DrawProgress, DrawReason, DrawReplacementOutcome, DrawResult, DrawWithReplacementResult,
};
pub(crate) use np_rules_events_domains::life::{LifeBatch, LifeGainPlan};
pub(crate) use np_rules_events_zones::data_ext::DepartureDemand;
pub(crate) use np_rules_events_departures::events::destruction_regeneration::{
    DestructionDraft, DestructionOutcome, DestructionProgress,
};
pub(crate) use np_rules_events_departures::events::library_disclosure::FaceUpExileProof;
pub(crate) use np_rules_events_departures::events::library_results::{CommittedLibraryAction, EntryRequirement};
pub(crate) use np_rules_events_zones::events::zone::{FaceDownArrival, ZoneDraft, ZoneProgress};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::choose_mana::ChooseManaRequest;
use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition, DelayedTriggerId};
use np_rules_state_data::events::damage::ReplacementChoice;
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind, QuantityDemand};
pub(crate) use np_rules_state_data::events::destruction_regeneration::{
    DeathExileMark, DestructionCause, DestructionChoice, DestructionContinuation, DestructionProposal,
};
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::triggers::{Trigger, TriggerSpec};
use np_rules_state_data::events::zone::ZoneSelection;
use np_rules_state_data::events::{
    DamageContinuation, DamageProposal, DamageSource, Event, EventError, EventId, EventKind,
    LibraryActionKind, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::{CharacteristicFacts, PhaseReturn};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    Card, ExileLinkLifetime, FaceState, ManaPool, ObjectRef, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::{Error, Viewer};

fn to_dom_draw_mode(mode: DrawMode) -> np_rules_events_domains::events::DrawMode {
    match mode {
        DrawMode::Opening => np_rules_events_domains::events::DrawMode::Opening,
        DrawMode::DuringPlay => np_rules_events_domains::events::DrawMode::DuringPlay,
    }
}
fn to_dom_zone_draft(draft: ZoneDraft) -> np_rules_events_domains::events::ZoneDraft {
    np_rules_events_domains::events::ZoneDraft {
        proposals: draft.proposals().to_vec(),
        options: draft.options().clone(),
        source_sacrifice: None,
    }
}
fn to_zone_prepared_aura(prepared: PreparedAuraAttachment) -> np_rules_events_zones::host::PreparedAuraAttachment {
    np_rules_events_zones::host::PreparedAuraAttachment {
        source: prepared.source,
        origin: prepared.origin,
        controller: prepared.controller,
        recipient: prepared.recipient,
        placement: match prepared.placement {
            AuraPlacement::Spell => np_rules_events_zones::host::AuraPlacement::Spell,
            AuraPlacement::Effect => np_rules_events_zones::host::AuraPlacement::Effect,
        },
    }
}

// UNRESOLVED REEXP: attachments_bestowed_enchant
// UNRESOLVED REEXP: attachments_current_object_attachment
// UNRESOLVED REEXP: attachments_prepare_aura_entry
pub(crate) use np_rules_events_occurrences::occurrences::attacking_opponent_for_exile;
pub(crate) use np_rules_events_occurrences::occurrences::bound_zone_cohort_count;
pub(crate) use np_rules_events_domains::draw_progress::can_apply_dredge;
// UNRESOLVED REEXP: combat_become_blocked_by_effect
// UNRESOLVED REEXP: combat_commit_attacking_entry
// UNRESOLVED REEXP: combat_declared_attacked_players
// UNRESOLVED REEXP: combat_prepare_fight_cohort
// UNRESOLVED REEXP: combat_require_blocking_this_combat
// UNRESOLVED REEXP: combat_suppress_combat_damage
// UNRESOLVED REEXP: commit_zone_change_attached_shim
pub(crate) use np_rules_events_core::phasing::copied_phase_trigger_event;
pub(crate) use np_rules_events_domains::counters::counter_name;
pub(crate) use np_rules_events_departures::events::departures::departure;
pub(crate) use np_rules_events_departures::events::library_disclosure::discard_receipt;
pub(crate) use np_rules_events_domains::draw_progress::drawn_card_matches;
pub(crate) use np_rules_events_zones::events::emit;
pub(crate) use np_rules_events_zones::events::emit_caused;
pub(crate) use np_rules_events_core::triggers::enqueue_reflexive_trigger;
pub(crate) use np_rules_events_core::paid_entry_method::entered_using_escape;
pub(crate) use np_rules_events_core::phasing::equipped_phasing_activation;
pub(crate) use np_rules_events_core::history::event_at;
pub(crate) use np_rules_events_zones::events::event_time;
pub(crate) use np_rules_events_zones::events::events_after;
pub(crate) use np_rules_events_core::event_context::hand_change_owner;
pub(crate) use np_rules_events_core::triggers::has_waiting_trigger_from;
pub(crate) use np_rules_events_departures::events::departures::is_current_turn_discard_arrival;
pub(crate) use np_rules_events_departures::events::departures::is_library_departure_for;
pub(crate) use np_rules_events_domains::initiative::is_program;
pub(crate) use np_rules_events_occurrences::occurrences::is_source_sacrifice_event;
pub(crate) use np_rules_events_zones::events::journal;
pub(crate) use np_rules_events_domains::life_replacement::lock_life_total_this_turn;
pub(crate) use np_rules_events_departures::events::destruction_regeneration::mark_death_exile;
pub(crate) use np_rules_events_domains::draw_progress::multiply_draw_amount;
pub(crate) use np_rules_events_domains::draw_progress::owner_draw_occurrence;
pub(crate) use np_rules_events_departures::events::departures::paid_departure;
pub(crate) use np_rules_events_departures::events::departures::paid_selected_departure;
pub(crate) use np_rules_events_domains::counters::prepare_resolved_counters;
pub(crate) use np_rules_events_domains::counters::prepare_resolved_counters_with_actor;
pub(crate) use np_rules_events_domains::life_replacement::prohibit_life_gain_this_turn;
pub(crate) use np_rules_events_domains::damage::prohibit_prevention_this_turn;
pub(crate) use np_rules_events_departures::events::library_disclosure::publish_face_up_exile_with_duration;
pub(crate) use np_rules_events_departures::events::library_disclosure::publish_hand_disclosure;
pub(crate) use np_rules_events_departures::events::library_disclosure::publish_own_graveyard_permanent_play;
pub(crate) use np_rules_events_domains::mana_production::publish_resolution_mana_paid;
pub(crate) use np_rules_events_departures::events::library_disclosure::publish_selected_library_reveal;
pub(crate) use np_rules_events_core::haunt::record_link;
pub(crate) use np_rules_events_core::reveal_foretold_cards;
pub(crate) use np_rules_events_zones::events::tail;
pub(crate) use np_rules_events_departures::events::library_disclosure::validate_held_public_library_reveal_caused;
pub(crate) use np_rules_events_domains::tap::validate_selected_tap_payment;
pub(crate) use np_rules_events_core::triggers::waiting_triggers_for_source;

pub(crate) fn publish_renown(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, source: ObjectRef, cause: Option<EventId>) -> Result<(), EventError> {
    np_rules_events_core::renown::publish(cb.events_core_host(), state, catalog, source, cause)
}

pub(crate) fn apply_life_batch(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, batch: LifeBatch) -> Result<(), EventError> {
    np_rules_events_domains::life::apply_life_batch(state, catalog, cb.events_domains_host(), batch)
}

pub(crate) fn apply_simultaneous_life_gains(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seats: &[SeatId], amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<(), EventError> {
    np_rules_events_domains::life::apply_simultaneous_life_gains(state, catalog, cb.events_domains_host(), seats, amount, source, cause)
}

pub(crate) fn attack_recipient_for_trigger(cb: &impl crate::EffectsFlowCallbacks, state: &State, context: &TriggerContext) -> Result<Option<AttackRecipient>, EventError>  {
    np_rules_events_occurrences::occurrences::attack_recipient_for_trigger(cb.events_occurrences_host(), state, context)
}

pub(crate) fn attacking_opponent_for_token(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, controller: SeatId, context: TriggerContext) -> Result<Option<SeatId>, EventError>  {
    np_rules_events_occurrences::occurrences::attacking_opponent_for_token(cb.events_occurrences_host(), state, catalog, controller, context)
}

pub(crate) fn available_dredge_options(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, seat: SeatId) -> Vec<(ObjectRef, u32)> {
    np_rules_events_domains::draw_progress::available_dredge_options(state, catalog, cb.events_domains_host(), seat)
}

pub(crate) fn beneficiary(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<SeatId, Error> {
    np_rules_events_domains::initiative::beneficiary(state, catalog, cb.events_domains_host(), entry)
}

pub(crate) fn bound_departure(cb: &impl crate::EffectsFlowCallbacks, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expected: DelayedFixedObjectAction,
) -> Result<ObjectRef, EventError> {
    np_rules_events_core::triggers::reanimation::bound_departure(
        cb.events_core_host(),
        state,
        catalog,
        entry,
        expected,
    )
}

pub(crate) fn commit_counters_with_catalog(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
    np_rules_events_domains::counters::commit_counters_with_catalog(state, catalog, cb.events_domains_host(), prepared)
}

pub(crate) fn commit_damage_with_catalog_cause(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, draft: DamageDraft, cause: Option<EventId>) -> Result<(), EventError> {
    np_rules_events_domains::damage::commit_damage_with_catalog_cause(state, catalog, cb.events_domains_host(), draft, cause)
}

pub(crate) fn commit_destructions(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
) -> Result<DestructionOutcome, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::destruction_regeneration::commit_destructions(host, state, catalog, draft)
    })
}

pub(crate) fn commit_draw_one(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, draft: Option<ZoneDraft>) -> Result<DrawResult, EventError> {
    np_rules_events_domains::draw_progress::commit_draw_one(state, catalog, cb.events_domains_host(), seat, to_dom_draw_mode(mode), draft.map(to_dom_zone_draft))
}

pub(crate) fn commit_draw_one_with_replacements(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, draft: Option<ZoneDraft>, cause: Option<EventId>, dredge_source: Option<ObjectRef>) -> Result<DrawWithReplacementResult, EventError> {
    np_rules_events_domains::draw_progress::commit_draw_one_with_replacements(state, catalog, cb.events_domains_host(), seat, to_dom_draw_mode(mode), draft.map(to_dom_zone_draft), cause, dredge_source)
}

pub(crate) fn commit_draw_with_miracle_window(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, draft: Option<ZoneDraft>, cause: Option<EventId>) -> Result<DrawWithReplacementResult, EventError> {
    np_rules_events_domains::draw_progress::commit_draw_with_miracle_window(state, catalog, cb.events_domains_host(), seat, draft.map(to_dom_zone_draft), cause)
}

pub(crate) fn commit_dredge_draw(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, source: ObjectRef, mill_count: u32, cause: Option<EventId>) -> Result<DrawReplacementOutcome, EventError> {
    np_rules_events_domains::draw_progress::commit_dredge_draw(state, catalog, cb.events_domains_host(), seat, source, mill_count, cause)
}

pub(crate) fn commit_effect_phase_out(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, roots: &[ObjectRef], requested: np_rules_state_data::layers::PhaseReturn) -> Result<Option<EventId>, EventError>  {
    np_rules_events_occurrences::occurrences::commit_effect_phase_out(cb.events_occurrences_host(), state, catalog, entry, roots, requested)
}

pub(crate) fn commit_ordinary_tap(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, object: ObjectRef, tapped: bool, cause: CommittedTapCause) -> Result<Option<EventId>, EventError> {
    np_rules_events_domains::tap::commit_ordinary_tap(state, catalog, cb.events_domains_host(), object, tapped, cause)
}

pub(crate) fn commit_ordinary_taps(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause) -> Result<Vec<EventId>, EventError> {
    np_rules_events_domains::tap::commit_ordinary_taps(state, catalog, cb.events_domains_host(), objects, tapped, cause)
}

pub(crate) fn commit_public_tap_state_snapshot(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool) -> Result<Vec<EventId>, EventError> {
    np_rules_events_domains::tap::commit_public_tap_state_snapshot(state, catalog, cb.events_domains_host(), objects, tapped)
}

pub(crate) fn commit_win_empty_library(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>) -> Result<DrawReplacementOutcome, EventError> {
    np_rules_events_domains::draw_progress::commit_win_empty_library(state, catalog, cb.events_domains_host(), seat, cause)
}

pub(crate) fn commit_zone_change(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError>  {
    np_rules_events_zones::events::zone::commit_zone_change(cb.events_zones_host(), state, catalog, draft)
}

pub(crate) fn commit_zone_change_with_demands(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError>  {
    np_rules_events_zones::events::zone::commit_zone_change_with_demands(cb.events_zones_host(), state, catalog, draft, demands)
}

pub(crate) fn created_token_group_firing<'a>(cb: &impl crate::EffectsFlowCallbacks, 
    state: &'a State,
    entry: &StackEntry,
) -> Option<&'a [ObjectRef]> {
    np_rules_events_core::triggers::created_token_group_firing(cb.events_core_host(), state, entry)
}

pub(crate) fn effective_draw_amount(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, seat: SeatId, base_amount: u32) -> Result<u32, EventError> {
    np_rules_events_domains::draw_progress::effective_draw_amount(state, catalog, cb.events_domains_host(), seat, base_amount)
}

pub(crate) fn effective_draw_amount_before_attempts(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, seat: SeatId, base_amount: u32, drawn: usize) -> Result<u32, EventError> {
    np_rules_events_domains::draw_progress::effective_draw_amount_before_attempts(state, catalog, cb.events_domains_host(), seat, base_amount, drawn)
}

pub(crate) fn enqueue_discovery_with_multipliers(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, event: EventId, spec: TriggerSpec, context: TriggerContext, source_damage: Option<DamageSource>, multipliable: bool) -> Result<(), EventError>  {
    np_rules_events_occurrences::occurrences::enqueue_discovery_with_multipliers(cb.events_occurrences_host(), state, catalog, event, spec, context, source_damage, multipliable)
}

pub(crate) fn enter_face_down(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, actor: SeatId, object: ObjectRef, form: np_rules_state_data::state::FaceDownForm, cause: Option<EventId>) -> Result<FaceDownArrival, EventError>  {
    np_rules_events_zones::events::zone::enter_face_down(cb.events_zones_host(), state, catalog, actor, object, form, cause)
}

pub(crate) fn entry_spent_color(cb: &impl crate::EffectsFlowCallbacks, state: &State, subject: ObjectRef, event: EventId, color: np_rules_state_data::artifacts::ManaColor) -> Result<bool, EventError>  {
    np_rules_events_occurrences::occurrences::entry_spent_color(cb.events_occurrences_host(), state, subject, event, color)
}

pub(crate) fn exchange_life_totals(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, first: SeatId, second: SeatId, source: Option<DamageSource>, cause: Option<EventId>) -> Result<bool, EventError> {
    np_rules_events_domains::life::exchange_life_totals(state, catalog, cb.events_domains_host(), first, second, source, cause)
}

pub(crate) fn exchange_life_with_value(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, characteristic_value: i32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<i32>, EventError> {
    np_rules_events_domains::life::exchange_life_with_value(state, catalog, cb.events_domains_host(), seat, characteristic_value, source, cause)
}

pub(crate) fn explorer_facts(cb: &impl crate::EffectsFlowCallbacks, 
    state: &State, catalog: &Catalog, subject: ObjectRef,
) -> Result<(SeatId, bool, bool), EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::library_results::explorer_facts(host, state, catalog, subject)
    })
}

pub(crate) fn grant_controlled_regeneration_shields(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<bool, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::destruction_regeneration::grant_controlled_regeneration_shields(host, state, catalog, entry)
    })
}

pub(crate) fn grant_regeneration_shield(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<EventId, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::destruction_regeneration::grant_regeneration_shield(host, state, catalog, entry, slot)
    })
}

pub(crate) fn grant_source_regeneration_shield(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::destruction_regeneration::grant_source_regeneration_shield(host, state, catalog, entry)
    })
}

pub(crate) fn granted_turn_loss_firing(cb: &impl crate::EffectsFlowCallbacks, state: &State, entry: &StackEntry) -> bool {
    np_rules_events_core::triggers::granted_turn_loss_firing(cb.events_core_host(), state, entry)
}

pub(crate) fn is_life_gain_prohibited(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, seat: SeatId) -> Result<bool, EventError> {
    np_rules_events_domains::life_replacement::is_life_gain_prohibited(state, catalog, cb.events_domains_host(), seat)
}

pub(crate) fn lose_life(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
    np_rules_events_domains::life::lose_life(state, catalog, cb.events_domains_host(), seat, amount, source, cause)
}

pub(crate) fn lose_life_batch(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, losses: &[(SeatId, u32)], source: Option<DamageSource>, cause: Option<EventId>) -> Result<Vec<EventId>, EventError> {
    np_rules_events_domains::life::lose_life_batch(state, catalog, cb.events_domains_host(), losses, source, cause)
}

pub(crate) fn move_zone_search_result(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: EntryRequirement,
) -> Result<ZoneArrival, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::library_results::move_zone_search_result(host, state, catalog, proposal, entry)
    })
}

pub(crate) fn own_graveyard_play_declaration(cb: &impl crate::EffectsFlowCallbacks, 
    state: &State, entry: &np_rules_state_data::scheduler::StackEntry,
) -> Result<EventId, np_rules_state_data::wire::Error>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::library_disclosure::own_graveyard_play_declaration(host, state, entry)
    })
}

pub(crate) fn prepare_damage_with_catalog(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, proposals: Vec<DamageProposal>) -> Result<DamageProgress, EventError> {
    np_rules_events_domains::damage::prepare_damage_with_catalog(state, catalog, cb.events_domains_host(), proposals)
}

pub(crate) fn prepare_destruction_progress(cb: &impl crate::EffectsFlowCallbacks, 
    state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionProgress, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::destruction_regeneration::prepare_destruction_progress(host, state, catalog, proposals, companions)
    })
}

pub(crate) fn prepare_draw_one(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>) -> Result<DrawProgress, EventError> {
    np_rules_events_domains::draw_progress::prepare_draw_one(state, catalog, cb.events_domains_host(), seat, cause)
}

pub(crate) fn prepare_zone_change(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<ZoneProgress, EventError>  {
    np_rules_events_zones::events::zone::prepare_zone_change(cb.events_zones_host(), state, catalog, proposals)
}

pub(crate) fn prepare_zone_with_options(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ZoneProgress, EventError>  {
    np_rules_events_zones::events::zone::prepare_zone_with_options(cb.events_zones_host(), state, catalog, proposals, options)
}

pub(crate) fn produce_fixed_effect_mana(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut np_rules_state_data::state::State,
    catalog: &np_rules_state_data::artifacts::Catalog,
    entry: &np_rules_state_data::scheduler::StackEntry,
    recipient: np_rules_state_data::state::SeatId,
    bundle: np_rules_state_data::artifacts::ManaBundle,
    retain_until: np_rules_state_data::artifacts::ManaRetention,
    restriction: Option<np_rules_state_data::artifacts::ManaSpendRestriction>,
) -> Result<np_rules_state_data::events::EventId, np_rules_state_data::events::EventError> {
    np_rules_events_domains::mana_production::produce_fixed_effect_mana(
        state,
        catalog,
        cb.events_domains_host(),
        entry,
        recipient,
        bundle,
        retain_until,
        restriction,
    )
}

pub(crate) fn publish_became_monstrous(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, permanent: ObjectRef, amount: u32) -> Result<Option<EventId>, EventError>  {
    np_rules_events_occurrences::occurrences::publish_became_monstrous(cb.events_occurrences_host(), state, catalog, permanent, amount)
}

pub(crate) fn publish_class_level_changed(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, permanent: ObjectRef, level: u8) -> Result<Option<EventId>, EventError>  {
    np_rules_events_occurrences::occurrences::publish_class_level_changed(cb.events_occurrences_host(), state, catalog, permanent, level)
}

pub(crate) fn publish_committed_draw(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, seat: SeatId, mode: np_rules_events_core::subscriptions::DrawMode) -> Result<EventId, EventError>  {
    let occ_mode = match mode {
        np_rules_events_core::subscriptions::DrawMode::Opening => np_rules_events_occurrences::events::DrawMode::Opening,
        np_rules_events_core::subscriptions::DrawMode::DuringPlay => np_rules_events_occurrences::events::DrawMode::DuringPlay,
    };
    np_rules_events_occurrences::occurrences::publish_committed_draw(cb.events_occurrences_host(), state, catalog, seat, occ_mode)
}

pub(crate) fn publish_created_token_entries(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, creator: SeatId, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError>  {
    np_rules_events_zones::events::zone::publish_created_token_entries(cb.events_zones_host(), state, catalog, creator, arrivals)
}

pub(crate) fn publish_day_night_observers(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError>  {
    np_rules_events_occurrences::occurrences::publish_day_night_observers(cb.events_occurrences_host(), state, catalog, event)
}

pub(crate) fn publish_dungeon_completion_observers(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError>  {
    np_rules_events_occurrences::occurrences::publish_dungeon_completion_observers(cb.events_occurrences_host(), state, catalog, event)
}

pub(crate) fn publish_effect_discard(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &np_rules_state_data::artifacts::Catalog,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::library_disclosure::publish_effect_discard(host, state, catalog, actor, owner, arrivals, cause)
    })
}

pub(crate) fn publish_library_result(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    result: CommittedLibraryAction,
) -> Result<EventId, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::library_results::publish_library_result(host, state, catalog, result)
    })
}

pub(crate) fn publish_transformation(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, before: CharacteristicFacts, from_face: np_rules_state_data::state::FaceState, cause: Option<EventId>) -> Result<(), EventError>  {
    np_rules_events_occurrences::occurrences::publish_transformation(cb.events_occurrences_host(), state, catalog, before, from_face, cause)
}

pub(crate) fn register_departure(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    arrival: &ZoneArrival,
    delay: ReanimateDelayedDeparture,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::reanimation::register_departure(
        cb.events_core_host(),
        state,
        catalog,
        entry,
        path,
        arrival,
        delay,
    )
}

pub(crate) fn resume_zone_change(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, mut continuation: ZoneContinuation, selection: ZoneSelection) -> Result<ZoneProgress, EventError>  {
    np_rules_events_zones::events::zone::resume_zone_change(cb.events_zones_host(), state, catalog, continuation, selection)
}

pub(crate) fn reveal_public_library_top_caused(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<Option<LibraryRevealReceipt>, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::library_disclosure::reveal_public_library_top_caused(host, state, owner, cause)
    })
}

pub(crate) fn schedule_registered_trigger(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
    registration: DelayedRegistration,
) -> Result<DelayedTriggerId, EventError> {
    np_rules_events_core::triggers::schedule_registered_trigger(
        cb.events_core_host(),
        state,
        catalog,
        clock,
        spec,
        cause,
        DelayedRegistration {
            repetition: registration.repetition,
            expires_turn: registration.expires_turn,
            referred: registration.referred,
        },
    )
}

pub(crate) fn schedule_trigger(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
) -> Result<DelayedTriggerId, EventError> {
    np_rules_events_core::triggers::schedule_trigger(
        cb.events_core_host(),
        state,
        catalog,
        clock,
        spec,
        cause,
    )
}

pub(crate) fn shuffle_library_for_effect(cb: &impl crate::EffectsFlowCallbacks, 
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<EventId, EventError>  {
    cb.with_events_departures_host(|host| {
        np_rules_events_departures::events::library_disclosure::shuffle_library_for_effect(host, state, owner, cause)
    })
}

pub(crate) fn take_on_resolution(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath) -> Result<bool, Error> {
    np_rules_events_domains::initiative::take_on_resolution(state, catalog, cb.events_domains_host(), entry, path)
}

pub(crate) fn validate_draw_continuation(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>, saved: &ZoneContinuation) -> Result<(), EventError> {
    np_rules_events_domains::draw_progress::validate_draw_continuation(state, catalog, cb.events_domains_host(), seat, cause, saved)
}

pub(crate) fn validate_room_cause(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, cause: EventId, before: Option<EventId>, owner: SeatId) -> Result<(), EventError> {
    np_rules_events_domains::initiative::validate_room_cause(state, catalog, cb.events_domains_host(), cause, before, owner)
}

pub(crate) fn validate_trigger_receipt(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), EventError>  {
    np_rules_events_occurrences::occurrences::validate_trigger_receipt(cb.events_occurrences_host(), state, catalog, trigger)
}

pub(crate) fn validate_zone_continuation(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, continuation: &ZoneContinuation) -> Result<(), EventError>  {
    np_rules_events_zones::events::zone::validate_zone_continuation(cb.events_zones_host(), state, catalog, continuation)
}

pub(crate) fn venture_cause(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<EventId, Error> {
    np_rules_events_domains::initiative::venture_cause(state, catalog, cb.events_domains_host(), entry)
}

// --- Combat & Attachments direct shims ---
pub(crate) fn combat_become_blocked_by_effect(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, attacker: ObjectRef, cause: Option<EventId>) -> Result<bool, Error> {
    np_rules_combat::combat::become_blocked_by_effect(cb.combat_host(), state, catalog, attacker, cause)
}
pub(crate) fn combat_commit_attacking_entry(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, input: EnteringAttack) -> Result<Option<EventId>, np_rules_combat::combat::CombatError> {
    np_rules_combat::combat::commit_attacking_entry(cb.combat_host(), state, catalog, input)
}
pub(crate) fn combat_prepare_fight_cohort(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, pairs: &[(ObjectRef, ObjectRef)]) -> Result<Vec<DamageProposal>, Error> {
    np_rules_combat::combat::creature_damage::prepare_fight_cohort(cb.combat_host(), state, catalog, pairs)
}
pub(crate) fn combat_require_blocking_this_combat(state: &mut State, requirement: BlockingRequirement) -> Result<bool, np_rules_combat::combat::CombatError> {
    np_rules_combat::combat::require_blocking_this_combat(state, requirement)
}
pub(crate) fn combat_suppress_combat_damage(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, source: ObjectRef, cause: EventId) -> Result<bool, np_rules_combat::combat::CombatError> {
    np_rules_combat::combat::suppress_combat_damage(cb.combat_host(), state, source, cause)
}
pub(crate) fn combat_declared_attacked_players(state: &State) -> Option<std::collections::BTreeSet<SeatId>> {
    np_rules_combat::combat::declared_attacked_players(state)
}
pub(crate) fn attachments_current_object_attachment(state: &State, source: ObjectRef) -> Result<Option<np_rules_combat::attachments::AttachmentLink>, Error> {
    np_rules_combat::attachments::current_object_attachment(state, source)
}
pub(crate) fn attachments_bestowed_enchant<'a>(catalog: &'a Catalog, card: &Card) -> Option<AuraEnchant> {
    np_rules_combat::attachments::bestowed_enchant(catalog, card)
}
pub(crate) fn attachments_prepare_aura_entry(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, spec: &AuraEnchant, source: ObjectRef, controller: SeatId, entry: AuraEntry) -> Result<AuraEntryProgress, Error> {
    np_rules_combat::attachments::prepare_aura_entry(cb.combat_host(), state, catalog, spec, source, controller, entry)
}
pub(crate) fn commit_zone_change_attached_shim(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, draft: ZoneDraft, spec: &AuraEnchant, prepared: PreparedAuraAttachment) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change_attached(cb.events_zones_host(), state, catalog, draft, spec, to_zone_prepared_aura(prepared))
}
