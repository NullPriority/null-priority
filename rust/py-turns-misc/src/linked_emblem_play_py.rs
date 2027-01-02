//! Python bindings for `_np_rules_native::linked_emblem_play`.

use _np_rules_native::linked_emblem_play::{EmblemSource, Identity};
use pyo3::prelude::*;

#[pyfunction]
pub fn linked_emblem_play_authorized(
    seat: &str,
    source: Identity,
    recorded_arrival: Identity,
    current_arrival: Identity,
    emblems: Vec<EmblemSource>,
) -> bool {
    _np_rules_native::linked_emblem_play::linked_emblem_play_authorized(
        seat,
        &source,
        &recorded_arrival,
        &current_arrival,
        &emblems,
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(linked_emblem_play_authorized, module)?)?;
    Ok(())
}
