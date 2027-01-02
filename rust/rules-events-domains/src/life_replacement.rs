//! Thin facade forwarding to `np_rules_events_damage::life_replacement`.

pub use np_rules_events_damage::life_replacement::{
    LifeChangeResolution, LifeReplacementPlayerScope, LifeReplacementRule, TurnGainProhibition,
    TurnGainProhibitionExt, expire_life_gain_prohibitions, lock_life_total_this_turn,
    prohibit_life_gain_this_turn,
};

use crate::damage_host_adapter::DamageHostAdapter;
use crate::events::EventError;
use crate::game::artifacts::Catalog;
use crate::game::state::{SeatId, State};
use crate::host::EventsDomainsHost;
use np_rules_events_damage::life_replacement as inner;

pub fn resolve_life_gain(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32) -> Result<LifeChangeResolution, EventError> {
    inner::resolve_life_gain(state, catalog, &DamageHostAdapter(host), seat, amount)
}
pub fn is_life_gain_prohibited(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId) -> Result<bool, EventError> {
    inner::is_life_gain_prohibited(state, catalog, &DamageHostAdapter(host), seat)
}
pub fn is_life_total_locked(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId) -> Result<bool, EventError> {
    inner::is_life_total_locked(state, catalog, &DamageHostAdapter(host), seat)
}
pub fn has_controller_damage_life_floor(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId) -> Result<bool, EventError> {
    inner::has_controller_damage_life_floor(state, catalog, &DamageHostAdapter(host), seat)
}
pub fn resolve_life_loss(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, seat: SeatId, amount: u32, is_radiation: bool) -> Result<LifeChangeResolution, EventError> {
    inner::resolve_life_loss(state, catalog, &DamageHostAdapter(host), seat, amount, is_radiation)
}
