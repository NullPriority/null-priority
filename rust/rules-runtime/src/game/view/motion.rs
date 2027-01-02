//! Thin forwarding shim for `np_rules_view::motion`.

use serde_json::Value;

use super::Observation;
use super::runtime_host::RuntimeViewHost;
use crate::game::events::Event;
use crate::game::state::State;

pub use np_rules_view::motion::VisibleBoundary;

pub(crate) fn attach(
    previous: &VisibleBoundary,
    current: &VisibleBoundary,
    view: &Observation,
    state: &State,
    journal: &[Event],
    rows: &mut [Value],
) {
    np_rules_view::motion::attach(&RuntimeViewHost, previous, current, view, state, journal, rows)
}
