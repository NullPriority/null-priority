//! Thin forwarding shim for `np_rules_view::commander`.

use super::Observation;
use super::runtime_host::RuntimeViewHost;
use crate::game::state::State;

pub(crate) fn populate(state: &State, view: &mut Observation, equipment: bool) {
    np_rules_view::commander::populate(&RuntimeViewHost, state, view, equipment)
}
