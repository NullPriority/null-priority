//! Thin forwarding shim for `np_rules_view::initiative`.

use super::Observation;
use super::runtime_host::RuntimeViewHost;
use crate::game::artifacts::Catalog;
use crate::game::state::State;
use crate::game::wire::Error;

pub use np_rules_view::initiative::Initiative;

pub(crate) fn mana_demand(catalog: &Catalog, obs: &Observation) -> Option<u32> {
    np_rules_view::initiative::mana_demand(&RuntimeViewHost, catalog, obs)
}

pub(crate) fn populate(
    catalog: &Catalog,
    state: &State,
    obs: &mut Observation,
    adaptive: bool,
) -> Result<(), Error> {
    np_rules_view::initiative::populate(&RuntimeViewHost, catalog, state, obs, adaptive)
}
