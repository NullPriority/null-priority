//! Thin shim forwarding to `np_rules_host_events::facades::triggers`.

use super::host_core::RuntimeEventsCoreHost as H;
use super::{EventError, EventId, TriggerContext};
use crate::game::artifacts::Catalog;
pub use crate::game::effects::delayed::{DelayedRegistration, DelayedTriggerRef};
use crate::game::layers::CharacteristicFacts;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use np_rules_host_events::facades::triggers as f;
pub use np_rules_events_core::triggers::{
    TriggerProgress, TriggerStateExt, enqueue_reflexive_trigger, enqueue_state_trigger,
    has_waiting_trigger_from, has_waiting_triggers, waiting_triggers_for_source,
};
pub use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition, DelayedTriggerId};
pub use np_rules_state_data::events::triggers::{Trigger, TriggerId, TriggerOrder, TriggerSpec, TriggerState};

pub mod reanimation;

pub fn next_triggers(state: &mut State, apnap: &[SeatId]) -> Result<TriggerProgress, EventError> { f::next_triggers(&H, state, apnap) }
pub fn validate_trigger_order(state: &State, order: &TriggerOrder) -> Result<(), EventError> { f::validate_trigger_order(&H, state, order) }
pub fn order_triggers(state: &mut State, order: &TriggerOrder, refs: &[TriggerId]) -> Result<Vec<Trigger>, EventError> { f::order_triggers(&H, state, order, refs) }
pub fn schedule_trigger(state: &mut State, catalog: &Catalog, clock: DelayClock, spec: TriggerSpec, cause: EventId) -> Result<DelayedTriggerId, EventError> { f::schedule_trigger(&H, state, catalog, clock, spec, cause) }
pub fn schedule_registered_trigger(state: &mut State, catalog: &Catalog, clock: DelayClock, spec: TriggerSpec, cause: EventId, registration: DelayedRegistration) -> Result<DelayedTriggerId, EventError> { f::schedule_registered_trigger(&H, state, catalog, clock, spec, cause, registration) }
pub fn advance_delays(state: &mut State, clock: DelayClock) -> Result<(), EventError> { f::advance_delays(&H, state, clock) }
pub(super) fn advance_delays_at(state: &mut State, boundary: EventId) -> Result<(), EventError> { f::advance_delays_at(&H, state, boundary) }
pub(super) fn advance_attack_delays_at(state: &mut State, event: EventId) -> Result<(), EventError> { f::advance_attack_delays_at(&H, state, event) }
pub(super) fn advance_spell_cast_delays_at(state: &mut State, cast_event: EventId, facts: &CharacteristicFacts) -> Result<(), EventError> { f::advance_spell_cast_delays_at(&H, state, cast_event, facts) }
pub(super) fn advance_entry_delays_at(state: &mut State, event: EventId) -> Result<(), EventError> { f::advance_entry_delays_at(&H, state, event) }
pub(super) fn valid_delayed_binding(state: &State, trigger: &Trigger, event: EventId) -> bool { f::valid_delayed_binding(&H, state, trigger, event) }
pub(crate) fn created_token_group_firing<'a>(state: &'a State, entry: &StackEntry) -> Option<&'a [ObjectRef]> { f::created_token_group_firing(&H, state, entry) }
pub(super) fn validate_saga_cast_rider_history(state: &State, catalog: &Catalog) -> Result<(), EventError> { f::validate_saga_cast_rider_history(&H, state, catalog) }
pub(crate) fn granted_turn_loss_firing(state: &State, entry: &StackEntry) -> bool { f::granted_turn_loss_firing(&H, state, entry) }
pub(crate) fn validate_delayed_firings(state: &State) -> Result<(), EventError> { f::validate_delayed_firings(&H, state) }
