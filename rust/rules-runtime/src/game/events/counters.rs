//! Thin shim forwarding to np_rules_events_domains::counters.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use super::{
    CommittedTapCause, DamageContinuation, DamageModifier, DamageProposal,
    DamageSource, DamageTarget, DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts,
    DrawMode, Event, EventError, EventId, EventKind, LibraryActionKind, ModifierId,
    NewDamageModifier, PaidDepartureKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal,
};
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardId, CardType, Catalog, CounterKind,
    ManaBundle, ManaColor, ManaCost, ManaRetention, ManaSpendRestriction, ObjectPredicate,
};
#[allow(unused_imports)]
use crate::game::combat::{AttackDeclaration, AttackRecipient, DeclaredBlockPair};
#[allow(unused_imports)]
use crate::game::layers::CharacteristicFacts;
#[allow(unused_imports)]
use crate::game::scheduler::{StackEntry, Step};
#[allow(unused_imports)]
use crate::game::state::{Card, ManaPool, ManaSourceLot, ObjectRef, RoomDoor, SeatId, StackId, State, Zone};
#[allow(unused_imports)]
use std::collections::{BTreeMap, BTreeSet};

pub use np_rules_state_data::events::counters::CounterPaymentCause;
pub use np_rules_events_domains::counters::{CounterDirection, ResolvedCounterLeg, CounterAmountUpdate, PaidCounterRemoval, PreparedCounters, CounterReceipt, CounterModification};
pub use np_rules_events_domains::counters::counter_name;
pub use np_rules_events_domains::counters::prepare_resolved_counters;
pub use np_rules_events_domains::counters::allows_permanent_counter_placement;
pub use np_rules_events_domains::counters::prepare_resolved_counters_with_actor;
pub use np_rules_events_domains::counters::prepare_player_counter_choices;
pub use np_rules_events_domains::counters::prepare_counter_payment;
pub use np_rules_events_domains::counters::prepare_selected_counter_payment;
pub use np_rules_events_domains::counters::validate_paid_counter_removal;
pub use np_rules_events_domains::counters::is_last_counter_removed;
pub use np_rules_events_domains::counters::is_counter_threshold_crossed;
pub use np_rules_events_domains::counters::counter_placed_occurrence_count;
pub use np_rules_events_domains::counters::apply_counter_modifications;
pub use np_rules_events_domains::counters::pair_annihilated_pt_counters;
pub use np_rules_events_domains::counters::stun_removal_leg;
pub use np_rules_events_domains::counters::ordered_removal_updates;

pub fn placement_creature_fact(state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<bool>, EventError> {
    np_rules_events_domains::counters::placement_creature_fact(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, object)
}
pub fn commit_counters(state: &mut State, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
    np_rules_events_domains::counters::commit_counters(state, &super::host_domains::RuntimeEventsDomainsHost, prepared)
}
pub fn commit_counters_recording_types(state: &mut State, catalog: Option<&Catalog>, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
    np_rules_events_domains::counters::commit_counters_recording_types(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, prepared)
}
pub fn discover_placed_counters(state: &mut State, catalog: &Catalog, receipts: &[CounterReceipt]) -> Result<(), EventError> {
    np_rules_events_domains::counters::discover_placed_counters(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, receipts)
}
pub fn discover_removed_counters(state: &mut State, catalog: &Catalog, receipts: &[CounterReceipt]) -> Result<(), EventError> {
    np_rules_events_domains::counters::discover_removed_counters(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, receipts)
}
pub fn commit_counters_with_catalog(state: &mut State, catalog: &Catalog, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
    np_rules_events_domains::counters::commit_counters_with_catalog(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, prepared)
}
