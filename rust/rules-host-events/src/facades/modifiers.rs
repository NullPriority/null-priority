//! Host-bound facade wrappers for `events::modifiers`.

use np_card_program::artifacts::damage_rules::PreventionProhibition;
use np_rules_events_domains::damage::{DamageModifier, DamageProposal, DamageTarget, ModifierId};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::damage::CounterRemovalSpec;
use np_rules_state_data::events::modifiers::{CatalogModifier, ScopedPreventionRule};
use np_rules_state_data::events::{EventError, NewDamageModifier};
use np_rules_state_data::state::{ObjectRef, SeatId, State};

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
pub fn gather<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<Vec<CatalogModifier>, EventError> {
    np_rules_events_core::modifiers::gather(host, state, catalog, proposals, active)
}

#[inline]
pub fn gather_with_counter_removals<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<(Vec<CatalogModifier>, Vec<(ModifierId, CounterRemovalSpec)>), EventError> {
    np_rules_events_core::modifiers::gather_with_counter_removals(
        host, state, catalog, proposals, active,
    )
}

#[inline]
pub fn gather_prevention_prohibitions<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<(SeatId, PreventionProhibition)>, EventError> {
    np_rules_events_core::modifiers::gather_prevention_prohibitions(host, state, catalog)
}

#[inline]
pub fn gather_scoped_prevention_prohibitions<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<Vec<ScopedPreventionRule>, EventError> {
    np_rules_events_core::modifiers::gather_scoped_prevention_prohibitions(
        host, state, catalog, proposals, active,
    )
}

#[inline]
pub fn register_chosen_source_shield<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    chosen_source: ObjectRef,
    subject: Option<DamageTarget>,
    limit: Option<u32>,
    expires_after_turn: Option<u64>,
    label: String,
) -> Result<ModifierId, EventError> {
    np_rules_events_core::modifiers::register_chosen_source_shield(
        host,
        state,
        chosen_source,
        subject,
        limit,
        expires_after_turn,
        label,
    )
}

#[inline]
pub fn register_chosen_source_redirection<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    chosen_source: ObjectRef,
    subject: Option<DamageTarget>,
    destination: DamageTarget,
    chosen_source_redirection_version: Option<u32>,
    expires_after_turn: Option<u64>,
    label: String,
) -> Result<ModifierId, EventError> {
    np_rules_events_core::modifiers::register_chosen_source_redirection(
        host,
        state,
        chosen_source,
        subject,
        destination,
        chosen_source_redirection_version,
        expires_after_turn,
        label,
    )
}

#[inline]
pub fn build_chosen_source_redirection_modifier(
    chosen_source: ObjectRef,
    subject: Option<DamageTarget>,
    destination: DamageTarget,
    chosen_source_redirection_version: Option<u32>,
    expires_after_turn: Option<u64>,
    label: String,
) -> Result<NewDamageModifier, EventError> {
    np_rules_events_core::modifiers::build_chosen_source_redirection_modifier(
        chosen_source,
        subject,
        destination,
        chosen_source_redirection_version,
        expires_after_turn,
        label,
    )
}
