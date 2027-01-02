//! Host-bound facade wrappers for `events::triggers`.

use np_rules_effects_permissions::delayed::DelayedRegistration;
use np_rules_events_core::host::DelayedRegistration as CoreDelayedRegistration;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::delayed::{DelayClock, DelayedTriggerId};
use np_rules_state_data::events::triggers::{Trigger, TriggerId, TriggerOrder, TriggerSpec};
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State};

use crate::{EventsAdapter, EventsHostCallbacks};

pub use np_rules_events_core::triggers::TriggerProgress;

#[inline]
pub fn next_triggers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    apnap: &[SeatId],
) -> Result<TriggerProgress, EventError> {
    np_rules_events_core::triggers::next_triggers(host, state, apnap)
}

#[inline]
pub fn validate_trigger_order<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    order: &TriggerOrder,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::validate_trigger_order(host, state, order)
}

#[inline]
pub fn order_triggers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    order: &TriggerOrder,
    refs: &[TriggerId],
) -> Result<Vec<Trigger>, EventError> {
    np_rules_events_core::triggers::order_triggers(host, state, order, refs)
}

#[inline]
pub fn schedule_trigger<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
) -> Result<DelayedTriggerId, EventError> {
    np_rules_events_core::triggers::schedule_trigger(host, state, catalog, clock, spec, cause)
}

#[inline]
pub fn schedule_registered_trigger<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    clock: DelayClock,
    spec: TriggerSpec,
    cause: EventId,
    registration: DelayedRegistration,
) -> Result<DelayedTriggerId, EventError> {
    np_rules_events_core::triggers::schedule_registered_trigger(
        host,
        state,
        catalog,
        clock,
        spec,
        cause,
        CoreDelayedRegistration {
            repetition: registration.repetition,
            expires_turn: registration.expires_turn,
            referred: registration.referred,
        },
    )
}

#[inline]
pub fn advance_delays<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    clock: DelayClock,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::advance_delays(host, state, clock)
}

#[inline]
pub fn advance_delays_at<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    boundary: EventId,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::advance_delays_at(host, state, boundary)
}

#[inline]
pub fn advance_attack_delays_at<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    event: EventId,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::advance_attack_delays_at(host, state, event)
}

#[inline]
pub fn advance_spell_cast_delays_at<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    cast_event: EventId,
    facts: &CharacteristicFacts,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::advance_spell_cast_delays_at(host, state, cast_event, facts)
}

#[inline]
pub fn advance_entry_delays_at<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    event: EventId,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::advance_entry_delays_at(host, state, event)
}

#[inline]
pub fn valid_delayed_binding<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    trigger: &Trigger,
    event: EventId,
) -> bool {
    np_rules_events_core::triggers::valid_delayed_binding(host, state, trigger, event)
}

#[inline]
pub fn created_token_group_firing<'a, C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &'a State,
    entry: &StackEntry,
) -> Option<&'a [ObjectRef]> {
    np_rules_events_core::triggers::created_token_group_firing(host, state, entry)
}

#[inline]
pub fn validate_saga_cast_rider_history<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::validate_saga_cast_rider_history(host, state, catalog)
}

#[inline]
pub fn granted_turn_loss_firing<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    entry: &StackEntry,
) -> bool {
    np_rules_events_core::triggers::granted_turn_loss_firing(host, state, entry)
}

#[inline]
pub fn validate_delayed_firings<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::validate_delayed_firings(host, state)
}
