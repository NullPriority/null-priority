//! Thin forwarding shim for `np_rules_view::opening`.

use super::Observation;
use super::runtime_host::RuntimeViewHost;
use crate::game::artifacts::Catalog;
use crate::game::state::State;

pub use np_rules_view::opening::OpeningPlan;

pub(crate) fn estimate(catalog: &Catalog, state: &State, obs: &Observation) -> Option<OpeningPlan> {
    np_rules_view::opening::estimate(&RuntimeViewHost, catalog, state, obs)
}
