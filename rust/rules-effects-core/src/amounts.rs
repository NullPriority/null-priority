//! Forwarding facade preserving `np_rules_effects_core::amounts` over
//! `np_rules_effects_amounts::amounts`.

pub use np_rules_effects_amounts::amounts::{
    QuantitySnapshot, contains_fraction_of_subject, eval_fraction_of_subject,
    uses_target_player_battlefield_count,
};

use np_rules_effects_amounts::amounts as inner;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::artifacts::cost::CostSlotId;
use np_rules_state_data::artifacts::quantity::{
    AmountExpr, ObjectRead, OpponentLifeLoss, QueryQuantity, TurnMetric,
};
use np_rules_state_data::events::{DepartureReceipt, Event};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::Error;

use crate::amounts_host::CoreAmountsHost;
use crate::host::EffectsCoreHost;

pub mod recipient_receipts {
    use np_rules_effects_amounts::amounts::recipient_receipts as inner;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::State;
    use np_rules_state_data::wire::Error;

    use crate::amounts_host::CoreAmountsHost;
    use crate::host::EffectsCoreHost;

    pub fn announced_opponents_creature_count(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<i32, Error> {
        inner::announced_opponents_creature_count(&CoreAmountsHost(host), state, catalog, entry)
    }

    pub fn graveyard_target_value(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<i32, Error> {
        inner::graveyard_target_value(&CoreAmountsHost(host), state, catalog, entry)
    }
}

pub fn current_turn_events<'a>(host: &dyn EffectsCoreHost, state: &'a State) -> Result<Vec<&'a Event>, Error> {
    inner::current_turn_events(&CoreAmountsHost(host), state)
}

pub fn read_turn_history(host: &dyn EffectsCoreHost, state: &State, controller: SeatId, metric: &TurnMetric) -> Result<Option<i32>, Error> {
    inner::read_turn_history(&CoreAmountsHost(host), state, controller, metric)
}

pub fn snapshot_public_query(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, quantity: &QueryQuantity, read: ObjectRead) -> Result<QuantitySnapshot, Error> {
    inner::snapshot_public_query(&CoreAmountsHost(host), state, catalog, entry, quantity, read)
}

pub fn snapshot_maximum_stat(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, quantity: &QueryQuantity) -> Result<QuantitySnapshot, Error> {
    inner::snapshot_maximum_stat(&CoreAmountsHost(host), state, catalog, entry, quantity)
}

pub fn magnitude_with_subject(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr, subject_value: i32) -> Result<u32, Error> {
    inner::magnitude_with_subject(&CoreAmountsHost(host), state, catalog, entry, expr, subject_value)
}

pub fn magnitude(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr) -> Result<u32, Error> {
    inner::magnitude(&CoreAmountsHost(host), state, catalog, entry, expr)
}

pub fn token_quantity(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr) -> Result<u32, Error> {
    inner::token_quantity(&CoreAmountsHost(host), state, catalog, entry, expr)
}

pub fn magnitude_with_source_counter_lki(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr) -> Result<u32, Error> {
    inner::magnitude_with_source_counter_lki(&CoreAmountsHost(host), state, catalog, entry, expr)
}

pub fn committed_cast_mana_value(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry) -> Result<u32, Error> {
    inner::committed_cast_mana_value(&CoreAmountsHost(host), state, entry)
}

pub fn opponent_life_loss(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, loss: &OpponentLifeLoss) -> Result<u32, Error> {
    inner::opponent_life_loss(&CoreAmountsHost(host), state, catalog, entry, seat, loss)
}

pub fn signed_value(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr) -> Result<i32, Error> {
    inner::signed_value(&CoreAmountsHost(host), state, catalog, entry, expr)
}

pub fn paid_sacrifice_receipt<'a>(host: &dyn EffectsCoreHost, state: &'a State, catalog: &Catalog, entry: &StackEntry, slot: CostSlotId) -> Result<(ObjectRef, &'a DepartureReceipt), Error> {
    inner::paid_sacrifice_receipt(&CoreAmountsHost(host), state, catalog, entry, slot)
}
