//! Thin facade forwarding to `np_rules_events_damage::life`.

pub use np_rules_events_damage::life::{LifeBatch, LifeGainPlan, can_pay_life, pay_life};

use crate::damage_host_adapter::DamageHostAdapter;
use crate::events::{DamageSource, EventError, EventId};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::host::EventsDomainsHost;
use np_rules_events_damage::life as inner;

pub fn apply_life_gain(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32, source: Option<DamageSource>) -> Result<(), EventError> {
    inner::apply_life_gain(state, catalog, &DamageHostAdapter(host), seat, amount, source)
}
pub fn apply_simultaneous_life_gains(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seats: &[SeatId], amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<(), EventError> {
    inner::apply_simultaneous_life_gains(state, catalog, &DamageHostAdapter(host), seats, amount, source, cause)
}
pub fn publish_gain(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<(), EventError> {
    inner::publish_gain(state, catalog, &DamageHostAdapter(host), seat, amount, source, cause)
}
pub fn publish_loss(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32, source: DamageSource, cause: EventId) -> Result<(), EventError> {
    inner::publish_loss(state, catalog, &DamageHostAdapter(host), seat, amount, source, cause)
}
pub fn can_pay_life_with_catalog(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32) -> Result<bool, EventError> {
    inner::can_pay_life_with_catalog(state, catalog, &DamageHostAdapter(host), seat, amount)
}
pub fn lose_life(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
    inner::lose_life(state, catalog, &DamageHostAdapter(host), seat, amount, source, cause)
}
pub fn lose_life_batch(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, losses: &[(SeatId, u32)], source: Option<DamageSource>, cause: Option<EventId>) -> Result<Vec<EventId>, EventError> {
    inner::lose_life_batch(state, catalog, &DamageHostAdapter(host), losses, source, cause)
}
pub fn pay_life_with_event(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
    inner::pay_life_with_event(state, catalog, &DamageHostAdapter(host), seat, amount, source, cause)
}
pub fn apply_life_batch(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, batch: LifeBatch) -> Result<(), EventError> {
    inner::apply_life_batch(state, catalog, &DamageHostAdapter(host), batch)
}
pub fn exchange_life_totals(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, first: SeatId, second: SeatId, source: Option<DamageSource>, cause: Option<EventId>) -> Result<bool, EventError> {
    inner::exchange_life_totals(state, catalog, &DamageHostAdapter(host), first, second, source, cause)
}
pub fn exchange_life_with_value(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, characteristic_value: i32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<i32>, EventError> {
    inner::exchange_life_with_value(state, catalog, &DamageHostAdapter(host), seat, characteristic_value, source, cause)
}
pub fn apply_entry_life_payment(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32, cause: Option<EventId>) -> Result<EventId, EventError> {
    inner::apply_entry_life_payment(state, catalog, &DamageHostAdapter(host), seat, amount, cause)
}
pub fn pay_activation_life(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, payer: SeatId, source: ObjectRef, ability: &str, amount: u32) -> Result<EventId, EventError> {
    inner::pay_activation_life(state, catalog, &DamageHostAdapter(host), payer, source, ability, amount)
}
