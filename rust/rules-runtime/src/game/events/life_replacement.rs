//! Thin shim forwarding to np_rules_events_domains::life_replacement.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
pub use np_card_program::event_spec::{LifeReplacementPlayerScope, LifeReplacementRule};
pub use np_rules_events_domains::life_replacement::{TurnGainProhibitionExt, LifeChangeResolution};
use super::EventError;
use crate::game::artifacts::Catalog;
use crate::game::state::{SeatId, State};
pub use np_rules_events_domains::life_replacement::prohibit_life_gain_this_turn;
pub use np_rules_events_domains::life_replacement::lock_life_total_this_turn;
pub use np_rules_events_domains::life_replacement::expire_life_gain_prohibitions;

pub fn resolve_life_gain(state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<LifeChangeResolution, EventError> {
    np_rules_events_domains::life_replacement::resolve_life_gain(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount)
}
pub fn is_life_gain_prohibited(state: &State, catalog: &Catalog, seat: SeatId) -> Result<bool, EventError> {
    np_rules_events_domains::life_replacement::is_life_gain_prohibited(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat)
}
pub fn is_life_total_locked(state: &State, catalog: &Catalog, seat: SeatId) -> Result<bool, EventError> {
    np_rules_events_domains::life_replacement::is_life_total_locked(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat)
}
pub fn has_controller_damage_life_floor(state: &State, catalog: &Catalog, seat: SeatId) -> Result<bool, EventError> {
    np_rules_events_domains::life_replacement::has_controller_damage_life_floor(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat)
}
pub fn resolve_life_loss(state: &State, catalog: &Catalog, seat: SeatId, amount: u32, is_radiation: bool) -> Result<LifeChangeResolution, EventError> {
    np_rules_events_domains::life_replacement::resolve_life_loss(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount, is_radiation)
}
