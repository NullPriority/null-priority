//! Thin shim forwarding to `np_rules_host_events::facades::mana_production`.

use super::host_domains::RuntimeEventsDomainsHost as H;
use super::{EventError, EventId};
use crate::game::artifacts::activation::{ManaOutput, QuantityManaBinding};
use crate::game::artifacts::cost::PaidObjectCost;
use crate::game::artifacts::{Catalog, ManaBundle, ManaRetention, ManaSpendRestriction};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, ReversibleManaStamp, SeatId, State};
use crate::game::wire::{Error, ManaModeId};
use np_rules_host_events::facades::mana_production as f;
use std::collections::BTreeSet;

pub use np_rules_events_domains::mana_production::{
    ManaLotSpec, ManaProductionProposal, ManaProductionReceipt, PreparedManaProduction,
    attack_target_limit, exact_mana_cost_payment, final_mana_sources, mana_bundle_before,
    mana_was_produced_by_treasure, publish_resolution_mana_paid,
    publish_resolution_mana_paid_with_catalog, validate_final_action_mana,
    validate_final_mana_history,
};

pub fn produce_effect_mana(state: &mut State, catalog: &Catalog, entry: &StackEntry, bundle: ManaBundle) -> Result<EventId, EventError> { f::produce_effect_mana(&H, state, catalog, entry, bundle) }
pub fn produce_fixed_effect_mana(state: &mut State, catalog: &Catalog, entry: &StackEntry, recipient: SeatId, bundle: ManaBundle, retain_until: ManaRetention, restriction: Option<ManaSpendRestriction>) -> Result<EventId, EventError> { f::produce_fixed_effect_mana(&H, state, catalog, entry, recipient, bundle, retain_until, restriction) }
pub fn produce_chosen_effect_mana(state: &mut State, catalog: &Catalog, entry: &StackEntry, bundle: ManaBundle, amount: u32, combination: bool, colors: [bool; 5]) -> Result<EventId, EventError> { f::produce_chosen_effect_mana(&H, state, catalog, entry, bundle, amount, combination, colors) }
pub fn quantity_mana_modes_with_binding(state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, output: &ManaOutput, binding: &QuantityManaBinding) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> { f::quantity_mana_modes_with_binding(&H, state, catalog, actor, source, output, binding) }
pub fn mana_modes(state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, output: &ManaOutput) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> { f::mana_modes(&H, state, catalog, actor, source, output) }
pub fn prepare_mana_production(state: &State, catalog: &Catalog, proposal: &ManaProductionProposal, excluded: &BTreeSet<ObjectRef>) -> Result<PreparedManaProduction, EventError> { f::prepare_mana_production(&H, state, catalog, proposal, excluded) }
pub fn prepare_mana_production_with_paid(proposal: &ManaProductionProposal, state: &State, catalog: &Catalog, excluded: &BTreeSet<ObjectRef>, paid_objects: &[PaidObjectCost]) -> Result<PreparedManaProduction, EventError> { f::prepare_mana_production_with_paid(&H, proposal, state, catalog, excluded, paid_objects) }
pub fn commit_mana_production(state: &mut State, catalog: &Catalog, prepared: PreparedManaProduction) -> Result<ManaProductionReceipt, EventError> { f::commit_mana_production(&H, state, catalog, prepared) }
pub fn commit_mana_production_with_undo(state: &mut State, catalog: &Catalog, prepared: PreparedManaProduction, reversible: Option<ReversibleManaStamp>) -> Result<ManaProductionReceipt, EventError> { f::commit_mana_production_with_undo(&H, state, catalog, prepared, reversible) }
