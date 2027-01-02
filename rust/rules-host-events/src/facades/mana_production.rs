//! Host-bound facade wrappers for `events::mana_production`.

use std::collections::BTreeSet;

use np_card_program::artifacts::activation::{ManaOutput, QuantityManaBinding};
use np_card_program::artifacts::{ManaBundle, ManaRetention, ManaSpendRestriction};
use np_game_state::mana::ReversibleManaStamp;
use np_rules_events_domains::mana_production::{
    ManaProductionProposal, ManaProductionReceipt, PreparedManaProduction,
};
use np_rules_state_data::artifacts::cost::PaidObjectCost;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::{Error, ManaModeId};

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
pub fn produce_effect_mana<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    bundle: ManaBundle,
) -> Result<EventId, EventError> {
    np_rules_events_domains::mana_production::produce_effect_mana(
        state, catalog, host, entry, bundle,
    )
}

#[allow(clippy::too_many_arguments)]
#[inline]
pub fn produce_fixed_effect_mana<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: SeatId,
    bundle: ManaBundle,
    retain_until: ManaRetention,
    restriction: Option<ManaSpendRestriction>,
) -> Result<EventId, EventError> {
    np_rules_events_domains::mana_production::produce_fixed_effect_mana(
        state,
        catalog,
        host,
        entry,
        recipient,
        bundle,
        retain_until,
        restriction,
    )
}

#[allow(clippy::too_many_arguments)]
#[inline]
pub fn produce_chosen_effect_mana<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    bundle: ManaBundle,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<EventId, EventError> {
    np_rules_events_domains::mana_production::produce_chosen_effect_mana(
        state,
        catalog,
        host,
        entry,
        bundle,
        amount,
        combination,
        colors,
    )
}

#[inline]
pub fn quantity_mana_modes_with_binding<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    output: &ManaOutput,
    binding: &QuantityManaBinding,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    np_rules_events_domains::mana_production::quantity_mana_modes_with_binding(
        state, catalog, host, actor, source, output, binding,
    )
}

#[inline]
pub fn mana_modes<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    np_rules_events_domains::mana_production::mana_modes(
        state, catalog, host, actor, source, output,
    )
}

#[inline]
pub fn prepare_mana_production<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposal: &ManaProductionProposal,
    excluded: &BTreeSet<ObjectRef>,
) -> Result<PreparedManaProduction, EventError> {
    np_rules_events_domains::mana_production::prepare_mana_production(
        state, catalog, host, proposal, excluded,
    )
}

#[inline]
pub fn prepare_mana_production_with_paid<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    proposal: &ManaProductionProposal,
    state: &State,
    catalog: &Catalog,
    excluded: &BTreeSet<ObjectRef>,
    paid_objects: &[PaidObjectCost],
) -> Result<PreparedManaProduction, EventError> {
    proposal.prepare_with_paid(state, catalog, host, excluded, paid_objects)
}

#[inline]
pub fn commit_mana_production<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    prepared: PreparedManaProduction,
) -> Result<ManaProductionReceipt, EventError> {
    np_rules_events_domains::mana_production::commit_mana_production(
        state, catalog, host, prepared,
    )
}

#[inline]
pub fn commit_mana_production_with_undo<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    prepared: PreparedManaProduction,
    reversible: Option<ReversibleManaStamp>,
) -> Result<ManaProductionReceipt, EventError> {
    np_rules_events_domains::mana_production::commit_mana_production_with_undo(
        state, catalog, host, prepared, reversible,
    )
}
