//! Internal bridges forwarding events::*, combat::*, ttachments::*, and layers::*
//! directly to lower crates via EffectsBoardCallbacks.

#![allow(unused_imports, dead_code)]

use std::collections::{BTreeMap, BTreeSet};

use crate::callbacks::EffectsBoardCallbacks;
use crate::ext::*;

use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction::{DeathExileScope, TokenCleanup};
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardType, CounterKind, Keyword, ManaBundle,
    ManaColor, ManaRetention, ManaSpendRestriction, ObjectPredicate,
};
use np_card_program::combat_spec::CreatureDamageMode;
use np_card_program::event_spec::subscriptions::CaseSolveCondition;
use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;
use np_game_state::private_domains::PreparedLibraryParcel;
use np_rules_combat::combat::CombatError;
use np_rules_events_domains::life_replacement::LifeChangeResolution;
use np_rules_layers::{CharacteristicFacts, CharacteristicRead};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::{AttackRecipient, CombatEvent};
use np_rules_state_data::effects::delayed::DelayClock;
use np_rules_state_data::events::damage::{
    DamageContinuation, DamageProposal, DamageSource, DamageTarget, ModifierId,
    NewDamageModifier, ReplacementChoice, ReplacementSelection,
};
use np_rules_state_data::events::departures::{
    DepartureCause, DepartureReceipt, PaidDepartureKind,
};
use np_rules_state_data::events::destruction_regeneration::{
    DeathExileMark, DestructionContinuation, DestructionProposal,
};
use np_rules_state_data::events::library_results::LibraryActionKind;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{
    MadnessRedirect, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
    ZoneSelection,
};
use np_rules_state_data::events::{
    Event, EventError, EventId, EventKind, LibraryRevealReceipt, Trigger, TriggerContext,
    TriggerSpec,
};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    AttachmentTarget, Card, ExileDesignationKind, ExileLink, ExileLinkLifetime, ManaPool,
    ObjectRef, PlayPermissionDuration, PrivateDomain, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::Error;

pub(crate) mod attachments {
    pub use np_rules_combat::attachments::{
        AttachmentLink, AttachmentPurpose, AuraEntry, AuraEntryChoice, AuraEntryFailure,
        AuraEntryProgress, AuraPlacement, PreparedAuraAttachment, PreparedControlledAttachment,
        PreparedEquipmentAttachment, current_object_attachment, prepare_reconfigure_detach,
    };
}

pub(crate) mod combat {
    pub use np_rules_combat::combat::{
        AttackRecipient, CombatEvent, EnteringAttack, EntryAim,
        attack_choice_values, attack_recipient, attack_recipient_for_declaration,
        beginning_combat_receipt, current_attackers, declaration_id, enlist,
        remove_from_combat,
    };
    pub mod creature_damage {
        pub use np_rules_combat::combat::creature_damage::CreatureDamageMode;
    }
    pub mod protection {
        pub use np_rules_combat::combat::protection::{ProtectionSource, protected_from};
    }
}

pub(crate) mod events {
    pub use np_rules_events_core::replacement_order::{
        TokenBatchEntry, TokenBatchOutcome, TokenDescriptor, TokenReplacementRuleRef,
    };
    pub use np_rules_events_core::subscriptions::DrawMode;
    pub use np_rules_events_domains::counters::{
        CounterDirection, CounterReceipt, PaidCounterRemoval, PreparedCounters, ResolvedCounterLeg,
    };
    pub use np_rules_events_domains::damage::{DamageDraft, DamageProgress};
    pub use np_rules_events_domains::draw_progress::{DrawProgress, DrawResult};
    pub use np_rules_events_domains::life::{LifeBatch, LifeGainPlan};
    pub use np_rules_events_departures::events::library_results::CommittedLibraryAction;
    pub use np_rules_events_zones::data_ext::DepartureDemand;
    pub use np_rules_events_departures::events::destruction_regeneration::{
        DestructionDraft, DestructionOutcome, DestructionProgress,
    };
    pub use np_rules_events_departures::events::library_disclosure::FaceUpExileProof;
    pub use np_rules_events_zones::events::zone::{ZoneDraft, ZoneProgress};
    pub use np_rules_state_data::events::damage::DamageSource;
    pub use np_rules_state_data::events::departures::PaidDepartureKind;
    pub use np_rules_state_data::events::library_results::LibraryActionKind;

    pub mod departures {
        pub use np_rules_state_data::events::departures::DepartureReceipt;
    }
    pub mod tap {
        pub use np_rules_state_data::events::tap::CommittedTapCause;
    }
    pub use np_rules_events_core::replacement_order::apply_token_creation_replacements;
    pub use np_rules_events_occurrences::occurrences::bound_soulbond_entry;
    pub use np_rules_events_occurrences::occurrences::bound_zone_cohort_count;
    pub use np_rules_events_occurrences::occurrences::claim_optional_trigger_result;
    pub use np_rules_events_domains::combat_observers::controlled_player_hit;
    pub use np_rules_events_domains::combat_observers::controlled_trample_damage_total;
    pub use np_rules_events_core::history::controller_had_battlefield_departure_this_turn;
    pub use np_rules_events_occurrences::turn_occurrences::controller_tokens_created_this_turn;
    pub use np_rules_events_core::history::crime_events_in_turn;
    pub use np_rules_events_core::damage_dealer_attachment_observed;
    pub use np_rules_events_core::damage_received_in_turn_rows;
    pub use np_rules_events_departures::events::departures::departure;
    pub use np_rules_events_departures::events::library_disclosure::discard_receipt;
    pub use np_rules_events_core::emit;
    pub use np_rules_events_core::emit_caused;
    pub use np_rules_events_core::history::event_at;
    pub use np_rules_events_core::event_context::event_changes;
    pub use np_rules_events_core::event_time;
    pub use np_rules_events_core::events_after;
    pub use np_rules_events_core::event_context::hand_change_owner;
    pub use np_rules_events_core::history::has_committed_crime_in_turn;
    pub use np_rules_events_core::has_event_time;
    pub use np_rules_events_domains::combat_observers::is_trample_damage_cohort;
    pub use np_rules_events_core::journal;
    pub use np_rules_events_zones::events::zone::madness_discard_redirect;
    pub use np_rules_events_core::mana_added_by_ability_this_turn;
    pub use np_rules_events_departures::events::destruction_regeneration::mark_death_exile;
    pub use np_rules_events_occurrences::occurrences::optional_trigger_result_available;
    pub use np_rules_events_departures::events::departures::paid_departure;
    pub use np_rules_events_departures::events::departures::paid_selected_departure;
    pub use np_rules_events_domains::counters::prepare_counter_payment;
    pub use np_rules_events_domains::counters::prepare_player_counter_choices;
    pub use np_rules_events_domains::counters::prepare_resolved_counters;
    pub use np_rules_events_domains::counters::prepare_resolved_counters_with_actor;
    pub use np_rules_events_departures::events::library_disclosure::publish_combat_impulse_exile;
    pub use np_rules_events_departures::events::library_disclosure::publish_face_up_exile_with_duration;
    pub use np_rules_events_departures::events::library_disclosure::publish_hand_disclosure;
    pub use np_rules_events_departures::events::library_disclosure::publish_opponent_top_for_turn;
    pub use np_rules_events_departures::events::library_disclosure::publish_opponent_top_prefix_until_next_own_turn;
    pub use np_rules_events_domains::mana_production::publish_resolution_mana_paid_with_catalog;
    pub use np_rules_events_departures::events::library_disclosure::publish_selected_library_reveal;
    pub use np_rules_events_occurrences::occurrences::publish_soulbond;
    pub use np_rules_events_domains::damage::register_damage_modifier;
    pub use np_rules_events_zones::events::entry_observers::shares_public_name;
    pub use np_rules_events_core::tail;
    pub use np_rules_events_departures::events::library_disclosure::validate_held_public_library_reveal;
    pub use np_rules_events_departures::events::library_disclosure::validate_held_public_library_reveal_caused;
    pub use np_rules_events_departures::events::library_disclosure::validate_owner_library_shuffle;
    pub use np_rules_events_domains::counters::validate_paid_counter_removal;
    pub use np_rules_events_core::triggers::waiting_triggers_for_source;
    pub mod occurrences {
        pub use np_rules_events_occurrences::occurrences::direct_attack_seats;
        pub use np_rules_events_occurrences::occurrences::entry_attached_player_attack_reward;
        pub use np_rules_events_occurrences::occurrences::entry_was_kicked;
        pub use np_rules_events_occurrences::occurrences::grouped_attack_drawer;
        pub use np_rules_events_occurrences::occurrences::opponent_attacking_attached_player;
        pub use np_rules_events_occurrences::occurrences::paid_reflexive_creature_facts;
        pub use np_rules_events_occurrences::occurrences::saddled_at_source_attack;
    }
    pub mod revealed_payment {
        pub use np_rules_events_core::revealed_payment::verify;
    }
}

fn to_dom_draw_mode(mode: events::DrawMode) -> np_rules_events_domains::events::DrawMode {
    match mode {
        events::DrawMode::Opening => np_rules_events_domains::events::DrawMode::Opening,
        events::DrawMode::DuringPlay => np_rules_events_domains::events::DrawMode::DuringPlay,
    }
}

fn to_dom_zone_draft(draft: events::ZoneDraft) -> np_rules_events_domains::events::ZoneDraft {
    np_rules_events_domains::events::ZoneDraft {
        proposals: draft.proposals().to_vec(),
        options: draft.options().clone(),
        source_sacrifice: None,
    }
}

fn to_zone_prepared_aura(
    prepared: attachments::PreparedAuraAttachment,
) -> np_rules_events_zones::host::PreparedAuraAttachment {
    np_rules_events_zones::host::PreparedAuraAttachment {
        source: prepared.source,
        origin: prepared.origin,
        controller: prepared.controller,
        recipient: prepared.recipient,
        placement: match prepared.placement {
            attachments::AuraPlacement::Spell => np_rules_events_zones::host::AuraPlacement::Spell,
            attachments::AuraPlacement::Effect => {
                np_rules_events_zones::host::AuraPlacement::Effect
            }
        },
    }
}

pub(crate) struct Ev<'a, C>(pub &'a C);
pub(crate) struct Cb<'a, C>(pub &'a C);

use self::attachments::{
    AttachmentPurpose, AuraEntry, AuraEntryChoice, AuraEntryProgress, PreparedAuraAttachment,
    PreparedControlledAttachment, PreparedEquipmentAttachment,
};
use self::combat::EnteringAttack;
use self::events::{
    CommittedLibraryAction, CounterReceipt, DamageDraft, DamageProgress, DepartureDemand,
    DestructionDraft, DestructionOutcome, DestructionProgress, DrawMode, DrawProgress, DrawResult,
    FaceUpExileProof, LifeBatch, PreparedCounters, ZoneDraft, ZoneProgress,
};
use np_rules_events_zones::events::zone::FaceDownArrival;

impl<'a, C: EffectsBoardCallbacks> Ev<'a, C> {
    pub fn apply_life_batch(&self, state: &mut State, catalog: &Catalog, batch: LifeBatch) -> Result<(), EventError> {
        np_rules_events_domains::life::apply_life_batch(state, catalog, self.0.events_domains_host(), batch)
    }
    pub fn apply_life_gain(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>) -> Result<(), EventError> {
        np_rules_events_domains::life::apply_life_gain(state, catalog, self.0.events_domains_host(), seat, amount, source)
    }
    pub fn attack_recipient_for_trigger(&self, state: &State, context: &TriggerContext) -> Result<Option<AttackRecipient>, EventError> {
        np_rules_events_occurrences::occurrences::attack_recipient_for_trigger(self.0.events_occurrences_host(), state, context)
    }
    pub fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, EventError> {
        np_rules_events_domains::life::can_pay_life_with_catalog(state, catalog, self.0.events_domains_host(), seat, amount)
    }
    pub fn change_permanent_control_caused(&self, 
    state: &mut State,
    permanent: ObjectRef,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
        np_rules_events_core::owner::change_permanent_control_caused(
        self.0.events_core_host(),
        state,
        permanent,
        controller,
        cause,
    )
    }
    pub fn commit_counters(&self, state: &mut State, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
        np_rules_events_domains::counters::commit_counters(state, self.0.events_domains_host(), prepared)
    }
    pub fn commit_counters_recording_types(&self, state: &mut State, catalog: Option<&Catalog>, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
        np_rules_events_domains::counters::commit_counters_recording_types(state, catalog, self.0.events_domains_host(), prepared)
    }
    pub fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
        np_rules_events_domains::counters::commit_counters_with_catalog(state, catalog, self.0.events_domains_host(), prepared)
    }
    pub fn commit_damage_with_catalog_cause(&self, state: &mut State, catalog: &Catalog, draft: DamageDraft, cause: Option<EventId>) -> Result<(), EventError> {
        np_rules_events_domains::damage::commit_damage_with_catalog_cause(state, catalog, self.0.events_domains_host(), draft, cause)
    }
    pub fn commit_destructions(&self, 
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
) -> Result<DestructionOutcome, EventError> {
        np_rules_events_departures::events::destruction_regeneration::commit_destructions(self.0.events_departures_host(), state, catalog, draft)
    }
    pub fn commit_draw_one(&self, state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, draft: Option<ZoneDraft>) -> Result<DrawResult, EventError> {
        np_rules_events_domains::draw_progress::commit_draw_one(state, catalog, self.0.events_domains_host(), seat, to_dom_draw_mode(mode), draft.map(to_dom_zone_draft))
    }
    pub fn commit_effect_phase_out(&self, state: &mut State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, roots: &[ObjectRef], requested: np_rules_layers::PhaseReturn) -> Result<Option<EventId>, EventError> {
        np_rules_events_occurrences::occurrences::commit_effect_phase_out(self.0.events_occurrences_host(), state, catalog, entry, roots, requested)
    }
    pub fn commit_effect_sacrifices(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError> {
        np_rules_events_zones::events::zone::commit_effect_sacrifices(self.0.events_zones_host(), state, catalog, draft, demands)
    }
    pub fn commit_goad(&self, state: &mut State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, permanent: ObjectRef, rest_of_game: bool) -> Result<Option<EventId>, EventError> {
        np_rules_events_occurrences::occurrences::commit_goad(self.0.events_occurrences_host(), state, catalog, entry, permanent, rest_of_game)
    }
    pub fn commit_ordinary_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, tapped: bool, cause: CommittedTapCause) -> Result<Option<EventId>, EventError> {
        np_rules_events_domains::tap::commit_ordinary_tap(state, catalog, self.0.events_domains_host(), object, tapped, cause)
    }
    pub fn commit_ordinary_taps(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause) -> Result<Vec<EventId>, EventError> {
        np_rules_events_domains::tap::commit_ordinary_taps(state, catalog, self.0.events_domains_host(), objects, tapped, cause)
    }
    pub fn commit_public_tap_state_snapshot(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool) -> Result<Vec<EventId>, EventError> {
        np_rules_events_domains::tap::commit_public_tap_state_snapshot(state, catalog, self.0.events_domains_host(), objects, tapped)
    }
    pub fn commit_stack_spell_zone(&self, state: &mut State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError> {
        np_rules_events_zones::events::zone::commit_stack_spell_zone(self.0.events_zones_host(), state, catalog, entry, draft)
    }
    pub fn commit_zone_change(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError> {
        np_rules_events_zones::events::zone::commit_zone_change(self.0.events_zones_host(), state, catalog, draft)
    }
    pub fn commit_zone_change_attached(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, enchant: &AuraEnchant, prepared: PreparedAuraAttachment) -> Result<ZoneArrival, EventError> {
        np_rules_events_zones::events::zone::commit_zone_change_attached(self.0.events_zones_host(), state, catalog, draft, enchant, to_zone_prepared_aura(prepared))
    }
    pub fn commit_zone_change_with_demands(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError> {
        np_rules_events_zones::events::zone::commit_zone_change_with_demands(self.0.events_zones_host(), state, catalog, draft, demands)
    }
    pub fn committed_tokens_publish(&self, state: &mut State, catalog: &Catalog, cause: EventId) -> Result<(), EventError> {
        np_rules_events_core::committed_tokens::publish(self.0.events_core_host(), state, catalog, cause)
    }
    pub fn damage_source_for_object(&self, state: &State, catalog: &Catalog, reference: ObjectRef) -> Result<Option<DamageSource>, EventError> {
        np_rules_events_occurrences::occurrences::damage_source_for_object(self.0.events_occurrences_host(), state, catalog, reference)
    }
    pub fn damage_source_for_resolution(&self, state: &State, catalog: &Catalog, reference: ObjectRef, sealed: Option<DamageSource>) -> Result<Option<DamageSource>, EventError> {
        np_rules_events_occurrences::occurrences::damage_source_for_resolution(self.0.events_occurrences_host(), state, catalog, reference, sealed)
    }
    pub fn defending_player_for_block_pair_trigger(&self, state: &State, context: &TriggerContext) -> Result<Option<SeatId>, EventError> {
        np_rules_events_occurrences::occurrences::defending_player_for_block_pair_trigger(self.0.events_occurrences_host(), state, context)
    }
    pub fn destruction_regeneration_commit_destructions_with_demands(&self, 
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<DestructionOutcome, EventError> {
        let dep_demands = demands
            .into_iter()
            .map(|(k, d)| {
                (
                    k,
                    np_rules_events_departures::events::departures::DepartureDemand {
                        effective: d.effective,
                        offering_cost: d.offering_cost,
                        damage: d.damage,
                        attachments: d.attachments,
                        attack_declaration: d.attack_declaration,
                        quantities: d.quantities,
                        counters: d.counters,
                        modified: d.modified,
                        attacking: d.attacking,
                    },
                )
            })
            .collect();
        np_rules_events_departures::events::destruction_regeneration::commit_destructions_with_demands(self.0.events_departures_host(), state, catalog, draft, dep_demands)
    }
    pub fn destruction_regeneration_grant_attached_regeneration_shield(&self, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    host: ObjectRef,
) -> Result<bool, EventError> {
        np_rules_events_departures::events::destruction_regeneration::grant_attached_regeneration_shield(self.0.events_departures_host(), state, catalog, entry, host)
    }
    pub fn discover_attachment_changed(&self, state: &mut State, catalog: &Catalog, event: EventId, attachment: ObjectRef, target_is_player: bool) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover_attachment_changed(self.0.events_occurrences_host(), state, catalog, event, attachment, target_is_player)
    }
    pub fn enter_face_down(&self, state: &mut State, catalog: &Catalog, actor: SeatId, object: ObjectRef, form: np_rules_state_data::state::FaceDownForm, cause: Option<EventId>) -> Result<FaceDownArrival, EventError> {
        np_rules_events_zones::events::zone::enter_face_down(self.0.events_zones_host(), state, catalog, actor, object, form, cause)
    }
    pub fn grant_regeneration_shield(&self, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<EventId, EventError> {
        np_rules_events_departures::events::destruction_regeneration::grant_regeneration_shield(self.0.events_departures_host(), state, catalog, entry, slot)
    }
    pub fn intervening_condition_holds(&self, state: &State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::intervening_condition_holds(self.0.events_occurrences_host(), state, catalog, entry)
    }
    pub fn investigations_publish(&self, 
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<(), EventError> {
        np_rules_events_core::investigations::publish(self.0.events_core_host(), state, catalog, seat, cause)
    }
    pub fn is_controller_end_step(&self, state: &State, controller: SeatId, occurrence: EventId) -> bool {
        np_rules_events_departures::events::library_disclosure::is_controller_end_step(self.0.events_departures_host(), state, controller, occurrence)
    }
    pub fn lose_life(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
        np_rules_events_domains::life::lose_life(state, catalog, self.0.events_domains_host(), seat, amount, source, cause)
    }
    pub fn lose_life_batch(&self, state: &mut State, catalog: &Catalog, losses: &[(SeatId, u32)], source: Option<DamageSource>, cause: Option<EventId>) -> Result<Vec<EventId>, EventError> {
        np_rules_events_domains::life::lose_life_batch(state, catalog, self.0.events_domains_host(), losses, source, cause)
    }
    pub fn move_zone(&self, state: &mut State, catalog: &Catalog, proposal: ZoneProposal) -> Result<ZoneArrival, EventError> {
        np_rules_events_zones::events::zone::move_zone(self.0.events_zones_host(), state, catalog, proposal)
    }
    pub fn move_zones_for_cost(&self, state:&mut State, catalog:&Catalog, costs:Vec<(ZoneProposal,DepartureCause,DepartureDemand)>) -> Result<Vec<ZoneArrival>,EventError> {
        np_rules_events_zones::events::zone::move_zones_for_cost(self.0.events_zones_host(), state, catalog, costs)
    }
    pub fn occurrences_damage_source_for_object(&self, state: &State, catalog: &Catalog, reference: ObjectRef) -> Result<Option<DamageSource>, EventError> {
        np_rules_events_occurrences::occurrences::damage_source_for_object(self.0.events_occurrences_host(), state, catalog, reference)
    }
    pub fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
        np_rules_events_domains::life::pay_life_with_event(state, catalog, self.0.events_domains_host(), seat, amount, source, cause)
    }
    pub fn prepare_damage_with_catalog(&self, state: &State, catalog: &Catalog, proposals: Vec<DamageProposal>) -> Result<DamageProgress, EventError> {
        np_rules_events_domains::damage::prepare_damage_with_catalog(state, catalog, self.0.events_domains_host(), proposals)
    }
    pub fn prepare_destruction_progress(&self, 
    state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionProgress, EventError> {
        np_rules_events_departures::events::destruction_regeneration::prepare_destruction_progress(self.0.events_departures_host(), state, catalog, proposals, companions)
    }
    pub fn prepare_destructions(&self, 
    state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionDraft, EventError> {
        np_rules_events_departures::events::destruction_regeneration::prepare_destructions(self.0.events_departures_host(), state, catalog, proposals, companions)
    }
    pub fn prepare_draw_one(&self, state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>) -> Result<DrawProgress, EventError> {
        np_rules_events_domains::draw_progress::prepare_draw_one(state, catalog, self.0.events_domains_host(), seat, cause)
    }
    pub fn prepare_zone_change(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<ZoneProgress, EventError> {
        np_rules_events_zones::events::zone::prepare_zone_change(self.0.events_zones_host(), state, catalog, proposals)
    }
    pub fn prepare_zone_with_options(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ZoneProgress, EventError> {
        np_rules_events_zones::events::zone::prepare_zone_with_options(self.0.events_zones_host(), state, catalog, proposals, options)
    }
    pub fn produce_chosen_effect_mana(&self, 
    state: &mut np_rules_state_data::state::State,
    catalog: &Catalog,
    entry: &np_rules_state_data::scheduler::StackEntry,
    bundle: np_card_program::artifacts::ManaBundle,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<EventId, EventError> {
        np_rules_events_domains::mana_production::produce_chosen_effect_mana(
        state,
        catalog,
        self.0.events_domains_host(),
        entry,
        bundle,
        amount,
        combination,
        colors,
    )
    }
    pub fn produce_fixed_effect_mana(&self, 
    state: &mut np_rules_state_data::state::State,
    catalog: &Catalog,
    entry: &np_rules_state_data::scheduler::StackEntry,
    recipient: np_rules_state_data::state::SeatId,
    bundle: np_card_program::artifacts::ManaBundle,
    retain_until: np_card_program::artifacts::ManaRetention,
    restriction: Option<np_card_program::artifacts::ManaSpendRestriction>,
) -> Result<EventId, EventError> {
        np_rules_events_domains::mana_production::produce_fixed_effect_mana(
        state,
        catalog,
        self.0.events_domains_host(),
        entry,
        recipient,
        bundle,
        retain_until,
        restriction,
    )
    }
    pub fn publish_airbend_arrival(&self, 
    state: &mut State,
    arrival: &ZoneArrival,
) -> Result<(), EventError> {
        np_rules_events_departures::events::library_disclosure::publish_airbend_arrival(self.0.events_departures_host(), state, arrival)
    }
    pub fn publish_attacking_opponent_top(&self, 
    state: &mut State, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>,
) -> Result<FaceUpExileProof, EventError> {
        np_rules_events_departures::events::library_disclosure::publish_attacking_opponent_top(self.0.events_departures_host(), state, actor, owner, arrivals, cause)
    }
    pub fn publish_created_token_entries(&self, state: &mut State, catalog: &Catalog, creator: SeatId, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError> {
        np_rules_events_zones::events::zone::publish_created_token_entries(self.0.events_zones_host(), state, catalog, creator, arrivals)
    }
    pub fn publish_distributed_token_entries(&self, state: &mut State, catalog: &Catalog, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError> {
        np_rules_events_zones::events::zone::publish_distributed_token_entries(self.0.events_zones_host(), state, catalog, arrivals)
    }
    pub fn publish_effect_discard(&self, 
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
        np_rules_events_departures::events::library_disclosure::publish_effect_discard(self.0.events_departures_host(), state, catalog, actor, owner, arrivals, cause)
    }
    pub fn publish_end_step_opponent_top(&self, 
    state: &mut State,
    actor: SeatId,
    owner: SeatId,
    arrival: &ZoneArrival,
    end_step: EventId,
) -> Result<FaceUpExileProof, EventError> {
        np_rules_events_departures::events::library_disclosure::publish_end_step_opponent_top(self.0.events_departures_host(), state, actor, owner, arrival, end_step)
    }
    pub fn publish_exploited(&self, state: &mut State, catalog: &Catalog, source: ObjectRef, sacrificed: ObjectRef, controller: SeatId, zone_event: EventId) -> Result<Option<EventId>, EventError> {
        np_rules_events_occurrences::occurrences::publish_exploited(self.0.events_occurrences_host(), state, catalog, source, sacrificed, controller, zone_event)
    }
    pub fn publish_library_result(&self, 
    state: &mut State,
    catalog: &Catalog,
    result: CommittedLibraryAction,
) -> Result<EventId, EventError> {
        np_rules_events_departures::events::library_results::publish_library_result(self.0.events_departures_host(), state, catalog, result)
    }
    pub fn publish_token_entries(&self, state: &mut State, catalog: &Catalog, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError> {
        np_rules_events_zones::events::zone::publish_token_entries(self.0.events_zones_host(), state, catalog, arrivals)
    }
    pub fn resolve_life_loss(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32, is_radiation: bool) -> Result<LifeChangeResolution, EventError> {
        np_rules_events_domains::life_replacement::resolve_life_loss(state, catalog, self.0.events_domains_host(), seat, amount, is_radiation)
    }
    pub fn resume_damage_with_catalog(&self, state: &State, catalog: &Catalog, mut suspended: DamageContinuation, selection: ReplacementSelection) -> Result<DamageProgress, EventError> {
        np_rules_events_domains::damage::resume_damage_with_catalog(state, catalog, self.0.events_domains_host(), suspended, selection)
    }
    pub fn resume_zone_change(&self, state: &State, catalog: &Catalog, mut continuation: ZoneContinuation, selection: ZoneSelection) -> Result<ZoneProgress, EventError> {
        np_rules_events_zones::events::zone::resume_zone_change(self.0.events_zones_host(), state, catalog, continuation, selection)
    }
    pub fn reveal_public_library_top(&self, 
    state: &mut State,
    owner: SeatId,
    shuffle: EventId,
) -> Result<Option<LibraryRevealReceipt>, EventError> {
        np_rules_events_departures::events::library_disclosure::reveal_public_library_top(self.0.events_departures_host(), state, owner, shuffle)
    }
    pub fn reveal_public_library_top_caused(&self, 
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<Option<LibraryRevealReceipt>, EventError> {
        np_rules_events_departures::events::library_disclosure::reveal_public_library_top_caused(self.0.events_departures_host(), state, owner, cause)
    }
    pub fn shuffle_library_below_selection(&self, 
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
    top: &[ObjectRef],
) -> Result<EventId, EventError> {
        np_rules_events_departures::events::library_disclosure::shuffle_library_below_selection(self.0.events_departures_host(), state, owner, cause, top)
    }
    pub fn shuffle_library_for_effect(&self, 
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
        np_rules_events_departures::events::library_disclosure::shuffle_library_for_effect(self.0.events_departures_host(), state, owner, cause)
    }
    pub fn subscriptions_opponent_has_more_lands(&self, 
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<bool, EventError> {
        np_rules_events_core::subscriptions::opponent_has_more_lands(
        self.0.events_core_host(),
        state,
        catalog,
        controller,
    )
    }
    pub fn validate_damage_continuation_with_catalog(&self, state: &State, catalog: &Catalog, suspended: &DamageContinuation) -> Result<(), EventError> {
        np_rules_events_domains::damage::validate_damage_continuation_with_catalog(state, catalog, self.0.events_domains_host(), suspended)
    }
    pub fn validate_draw_continuation(&self, state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>, saved: &ZoneContinuation) -> Result<(), EventError> {
        np_rules_events_domains::draw_progress::validate_draw_continuation(state, catalog, self.0.events_domains_host(), seat, cause, saved)
    }
    pub fn validate_zone_continuation(&self, state: &State, catalog: &Catalog, continuation: &ZoneContinuation) -> Result<(), EventError> {
        np_rules_events_zones::events::zone::validate_zone_continuation(self.0.events_zones_host(), state, catalog, continuation)
    }
}

impl<'a, C: EffectsBoardCallbacks> Cb<'a, C> {
    pub fn attacking_entry_candidates(&self, 
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<AttackRecipient>, CombatError> {
        np_rules_combat::combat::attacking_entry_candidates(self.0.combat_host(), state, catalog, actor)
    }
    pub fn commit_attacking_entry(&self, 
    state: &mut State,
    catalog: &Catalog,
    input: EnteringAttack,
) -> Result<Option<EventId>, CombatError> {
        np_rules_combat::combat::commit_attacking_entry(self.0.combat_host(), state, catalog, input)
    }
    pub fn creature_damage_live_battlefield_creatures(&self, 
    state: &State,
    catalog: &Catalog,
    exclude: Option<ObjectRef>,
) -> Result<Vec<ObjectRef>, Error> {
        np_rules_combat::combat::creature_damage::live_battlefield_creatures(
        self.0.combat_host(),
        state,
        catalog,
        exclude,
    )
    }
    pub fn creature_damage_prepare_cohort_damage(&self, 
    state: &State,
    catalog: &Catalog,
    strikers: &[ObjectRef],
    recipients: &[ObjectRef],
    mode: CreatureDamageMode,
    skip_self: bool,
) -> Result<Vec<DamageProposal>, Error> {
        np_rules_combat::combat::creature_damage::prepare_cohort_damage(
        self.0.combat_host(),
        state,
        catalog,
        strikers,
        recipients,
        mode,
        skip_self,
    )
    }
    pub fn creature_damage_prepare_creature_damage(&self, 
    state: &State,
    catalog: &Catalog,
    striker: Option<ObjectRef>,
    other: Option<ObjectRef>,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
        np_rules_combat::combat::creature_damage::prepare_creature_damage(
        self.0.combat_host(),
        state,
        catalog,
        striker,
        other,
        mode,
    )
    }
    pub fn creature_damage_prepare_power_to_own_controller(&self, 
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<Vec<DamageProposal>, Error> {
        np_rules_combat::combat::creature_damage::prepare_power_to_own_controller(
        self.0.combat_host(),
        state,
        catalog,
        object,
    )
    }
    pub fn defending_players(&self, state: &State) -> Vec<SeatId> {
        np_rules_combat::combat::defending_players(self.0.combat_host(), state)
    }
    pub fn install_created_attack_grants(&self, 
    state: &mut State,
    catalog: &Catalog,
    beginning: EventId,
    controller: SeatId,
    recipients: &[ObjectRef],
) -> Result<(), CombatError> {
        np_rules_combat::combat::install_created_attack_grants(
        self.0.combat_host(),
        state,
        catalog,
        beginning,
        controller,
        recipients,
    )
    }
    pub fn ongoing_attachment_is_legal_in(&self, 
    characteristics: &CharacteristicRead<'_>,
    facts: &CharacteristicFacts,
) -> Result<bool, Error> {
        let cread = np_rules_combat::host::CharacteristicRead::new(
        characteristics.state(),
        characteristics.catalog(),
        self.0.combat_host(),
    );
    np_rules_combat::attachments::ongoing_attachment_is_legal_in(&cread, facts)
    }
    pub fn prepare_aura_entry(&self, 
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    source: ObjectRef,
    controller: SeatId,
    entry: AuraEntry,
) -> Result<AuraEntryProgress, Error> {
        np_rules_combat::attachments::prepare_aura_entry(
        self.0.combat_host(),
        state,
        catalog,
        spec,
        source,
        controller,
        entry,
    )
    }
    pub fn prepare_controlled_attachment(&self, 
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    recipient: AttachmentTarget,
) -> Result<Option<PreparedControlledAttachment>, Error> {
        np_rules_combat::attachments::prepare_controlled_attachment(
        self.0.combat_host(),
        state,
        catalog,
        actor,
        source,
        recipient,
    )
    }
    pub fn prepare_controlled_attachments(&self, 
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    recipient: AttachmentTarget,
) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error> {
        np_rules_combat::attachments::prepare_controlled_attachments(
        self.0.combat_host(),
        state,
        catalog,
        actor,
        recipient,
    )
    }
    pub fn prepare_equipment_attachment(&self, 
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    recipient: ObjectRef,
    purpose: AttachmentPurpose<'_>,
) -> Result<Option<PreparedEquipmentAttachment>, Error> {
        np_rules_combat::attachments::prepare_equipment_attachment(
        self.0.combat_host(),
        state,
        catalog,
        source,
        recipient,
        purpose,
    )
    }
    pub fn resume_aura_entry(&self, 
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    choice: &AuraEntryChoice,
    selected: ObjectRef,
) -> Result<PreparedAuraAttachment, Error> {
        np_rules_combat::attachments::resume_aura_entry(
        self.0.combat_host(),
        state,
        catalog,
        spec,
        choice,
        selected,
    )
    }
}

pub(crate) struct Ly<'a, C>(pub &'a C);

impl<'a, C: EffectsBoardCallbacks> Ly<'a, C> {
    pub fn add_copy_values_for_duration(&self, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], values: np_rules_layers::CopyValues, duration: np_card_program::layer_spec::Duration) -> Result<bool, Error> {
        np_rules_layers::add_copy_values_for_duration(self.0.layer_host(), state, catalog, recipients, values, duration)
    }
    pub fn add_creature_subtype_persistent(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, subtype: String) -> Result<bool, Error> {
        np_rules_layers::add_creature_subtype_persistent(self.0.layer_host(), state, catalog, target, subtype)
    }
    pub fn add_creature_subtype_set_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], set: np_card_program::artifacts::instruction::CreatureSubtypeSet, delta: Option<[i32; 2]>) -> Result<bool, Error> {
        np_rules_layers::add_creature_subtype_set_until_end_of_turn(self.0.layer_host(), state, catalog, recipients, set, delta)
    }
    pub fn add_declaration_restriction_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, rule: np_card_program::combat_spec::DeclarationRestriction) -> Result<(), Error> {
        np_rules_layers::add_declaration_restriction_until_end_of_turn(self.0.layer_host(), state, catalog, target, rule)
    }
    pub fn add_land_creature_animation_persistent(&self, state: &mut State, catalog: &Catalog, target: ObjectRef) -> Result<bool, Error> {
        np_rules_layers::add_land_creature_animation_persistent(self.0.layer_host(), state, catalog, target)
    }
    pub fn add_modifier_through_next_turn(&self, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], controller: SeatId, modifier: np_card_program::layer_spec::Modifier) -> Result<bool, Error> {
        np_rules_layers::add_modifier_through_next_turn(self.0.layer_host(), state, catalog, recipients, controller, modifier)
    }
    pub fn add_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, modifier: np_card_program::layer_spec::Modifier) -> Result<(), Error> {
        np_rules_layers::add_until_end_of_turn(self.0.layer_host(), state, catalog, target, modifier)
    }
    pub fn add_until_end_of_turn_set(&self, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], modifier: np_card_program::layer_spec::Modifier) -> Result<(), Error> {
        np_rules_layers::add_until_end_of_turn_set(self.0.layer_host(), state, catalog, recipients, modifier)
    }
    pub fn add_zone_object_keywords(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, keywords: Vec<Keyword>) -> Result<(), Error> {
        np_rules_layers::add_zone_object_keywords(self.0.layer_host(), state, catalog, target, keywords)
    }
    pub fn apply_citizen_bonus_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef]) -> Result<(), Error> {
        np_rules_layers::apply_citizen_bonus_until_end_of_turn(self.0.layer_host(), state, catalog, recipients)
    }
    pub fn become_aura_enchant_creature_persistent(&self, state: &mut State, catalog: &Catalog, target: ObjectRef) -> Result<bool, Error> {
        np_rules_layers::become_aura_enchant_creature_persistent(self.0.layer_host(), state, catalog, target)
    }
    pub fn controller_largest_creature_type_group(&self, state: &State, catalog: &Catalog, controller: SeatId) -> Result<u32, Error> {
        np_rules_layers::controller_largest_creature_type_group(self.0.layer_host(), state, catalog, controller)
    }
    pub fn copy_values_from_object(&self, state: &State, catalog: &Catalog, model_ref: ObjectRef) -> Result<Option<np_rules_layers::CopyValues>, Error> {
        np_rules_layers::copy_values_from_object(self.0.layer_host(), state, catalog, model_ref)
    }
    pub fn count_controlled_type(&self, state: &State, catalog: &Catalog, controller: SeatId, card_type: CardType) -> Result<i32, Error> {
        np_rules_layers::count_controlled_type(self.0.layer_host(), state, catalog, controller, card_type)
    }
    pub fn count_devotion(&self, state: &State, catalog: &Catalog, controller: SeatId, colors: &[ManaColor]) -> Result<Option<i64>, Error> {
        np_rules_layers::count_devotion(self.0.layer_host(), state, catalog, controller, colors)
    }
    pub fn current_characteristics(&self, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, target)
    }
    pub fn distinct_attackers_this_turn(&self, state: &State, controller: Option<SeatId>) -> Result<usize, Error> {
        np_rules_layers::distinct_attackers_this_turn(self.0.layer_host(), state, controller)
    }
    pub fn mana_value_of(&self, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<u32>, Error> {
        np_rules_layers::predicates::mana_value_of(self.0.layer_host(), state, catalog, target)
    }
    pub fn matches_with_state(&self, state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, query: &ObjectPredicate, context: np_rules_layers::MatchContext) -> bool {
        np_rules_layers::predicates::matches_with_state(self.0.layer_host(), state, catalog, card, facts, query, context)
    }
    pub fn public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &np_card_program::artifacts::quantity::PublicCondition, context: np_rules_layers::MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error> {
        np_rules_layers::public_condition_holds(self.0.layer_host(), state, catalog, condition, context, recipient)
    }
    pub fn public_effect_condition_holds(&self, state: &State, catalog: &Catalog, condition: &np_card_program::artifacts::quantity::PublicCondition, context: np_rules_layers::MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error> {
        np_rules_layers::public_effect_condition_holds(self.0.layer_host(), state, catalog, condition, context, recipient)
    }
    pub fn quantity_stat_deltas(&self, state: &State, catalog: &Catalog, modifier: &np_card_program::artifacts::quantity::QuantityModifier, context: np_rules_layers::MatchContext) -> Result<Option<(i32, i32)>, Error> {
        np_rules_layers::quantity_stat_deltas(self.0.layer_host(), state, catalog, modifier, context)
    }
    pub fn read_quantity(&self, state: &State, catalog: &Catalog, quantity: &np_card_program::artifacts::quantity::QueryQuantity, context: np_rules_layers::MatchContext, stage: np_rules_layers::ReadStage) -> Result<Option<i32>, Error> {
        np_rules_layers::read_quantity(self.0.layer_host(), state, catalog, quantity, context, stage)
    }
    pub fn read_quantity_wide(&self, state: &State, catalog: &Catalog, quantity: &np_card_program::artifacts::quantity::QueryQuantity, context: np_rules_layers::MatchContext, stage: np_rules_layers::ReadStage) -> Result<Option<i64>, Error> {
        np_rules_layers::read_quantity_wide(self.0.layer_host(), state, catalog, quantity, context, stage)
    }
    pub fn read_source_stat(&self, state: &State, catalog: &Catalog, source: ObjectRef, characteristic: np_card_program::artifacts::quantity::EffectiveStat) -> Result<Option<i32>, Error> {
        np_rules_layers::read_source_stat(self.0.layer_host(), state, catalog, source, characteristic)
    }
    pub fn read_target_stat(&self, state: &State, catalog: &Catalog, target: ObjectRef, characteristic: np_card_program::artifacts::quantity::EffectiveStat) -> Result<Option<i32>, Error> {
        np_rules_layers::read_target_stat(self.0.layer_host(), state, catalog, target, characteristic)
    }
    #[allow(clippy::too_many_arguments)]
    pub fn reduce_extended(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        reduction: np_rules_layers::ExtendedReduction,
        context: np_rules_layers::MatchContext,
        stage: np_rules_layers::ReadStage,
        members: Vec<ObjectRef>,
    ) -> Result<i64, Error> {
        let frame = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let iter = members.into_iter().map(|obj| state.object(obj).map(Some).map_err(Into::into));
        np_rules_layers::reduce_extended(self.0.layer_host(), &frame, predicate, reduction, context, stage, iter)
    }
    pub fn select_battlefield(&self, state: &State, catalog: &Catalog, query: &ObjectPredicate, context: np_rules_layers::MatchContext) -> Result<Vec<ObjectRef>, Error> {
        np_rules_layers::predicates::select_battlefield(self.0.layer_host(), state, catalog, query, context)
    }
    pub fn set_base_pt_persistent(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: i32, base_toughness: i32) -> Result<bool, Error> {
        np_rules_layers::set_base_pt_persistent(self.0.layer_host(), state, catalog, target, base_power, base_toughness)
    }
    pub fn set_base_pt_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: i32, base_toughness: i32) -> Result<bool, Error> {
        np_rules_layers::set_base_pt_until_end_of_turn(self.0.layer_host(), state, catalog, target, base_power, base_toughness)
    }
    pub fn set_source_characteristics_for_duration(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: np_card_program::layer_spec::Duration) -> Result<bool, Error> {
        np_rules_layers::set_source_characteristics_for_duration(self.0.layer_host(), state, catalog, target, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration)
    }
    pub fn unique_player_maximum(&self, state: &State, catalog: &Catalog, metric: &np_card_program::artifacts::quantity::PlayerMaximumMetric) -> Result<Option<SeatId>, Error> {
        np_rules_layers::unique_player_maximum(self.0.layer_host(), state, catalog, metric)
    }
    pub fn validate_journal(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        np_rules_layers::validate_journal(self.0.layer_host(), state, catalog)
    }
}
