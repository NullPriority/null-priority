//! Host-bound facade wrappers for `events::destruction_regeneration`.

use std::collections::BTreeMap;

use np_rules_events_departures::events::departures::DepartureDemand;
use np_rules_events_departures::events::destruction_regeneration::{
    DestructionDraft, DestructionOutcome, DestructionProgress,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionContinuation, DestructionProposal, DestructionSelection,
};
use np_rules_state_data::events::zone::ZoneProposal;
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, State};

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
pub fn grant_regeneration_shield<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<EventId, EventError> {
    np_rules_events_departures::events::destruction_regeneration::grant_regeneration_shield(
        host, state, catalog, entry, slot,
    )
}

#[inline]
pub fn grant_source_regeneration_shield<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, EventError> {
    np_rules_events_departures::events::destruction_regeneration::grant_source_regeneration_shield(
        host, state, catalog, entry,
    )
}

#[inline]
pub fn grant_attached_regeneration_shield<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    attached_host: ObjectRef,
) -> Result<bool, EventError> {
    np_rules_events_departures::events::destruction_regeneration::grant_attached_regeneration_shield(
        host,
        state,
        catalog,
        entry,
        attached_host,
    )
}

#[inline]
pub fn grant_controlled_regeneration_shields<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, EventError> {
    np_rules_events_departures::events::destruction_regeneration::grant_controlled_regeneration_shields(
        host, state, catalog, entry,
    )
}

#[inline]
pub fn prepare_destructions<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionDraft, EventError> {
    np_rules_events_departures::events::destruction_regeneration::prepare_destructions(
        host, state, catalog, proposals, companions,
    )
}

#[inline]
pub fn prepare_destruction_progress<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionProgress, EventError> {
    np_rules_events_departures::events::destruction_regeneration::prepare_destruction_progress(
        host, state, catalog, proposals, companions,
    )
}

#[inline]
pub fn validate_destruction_continuation<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    held: &DestructionContinuation,
) -> Result<(), EventError> {
    np_rules_events_departures::events::destruction_regeneration::validate_destruction_continuation(
        host, state, catalog, held,
    )
}

#[inline]
pub fn resume_destruction<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    held: DestructionContinuation,
    selection: DestructionSelection,
) -> Result<DestructionProgress, EventError> {
    np_rules_events_departures::events::destruction_regeneration::resume_destruction(
        host, state, catalog, held, selection,
    )
}

#[inline]
pub fn commit_destructions<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
) -> Result<DestructionOutcome, EventError> {
    np_rules_events_departures::events::destruction_regeneration::commit_destructions(
        host, state, catalog, draft,
    )
}

#[inline]
pub fn commit_destructions_with_demands<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<DestructionOutcome, EventError> {
    np_rules_events_departures::events::destruction_regeneration::commit_destructions_with_demands(
        host, state, catalog, draft, demands,
    )
}
