//! Python bindings for `_np_rules_native::graveyard_arrival_batch`.

use _np_rules_native::graveyard_arrival_batch::Profile;
use pyo3::prelude::*;

#[pyfunction]
fn graveyard_arrival_batch(text: &str) -> Option<Profile> {
    _np_rules_native::graveyard_arrival_batch::graveyard_arrival_batch(text)
}

#[pyfunction]
fn death_exile_arrival_batch(text: &str) -> bool {
    text == "exile it and return to the battlefield all artifact and creature cards in your graveyard that were put there from the battlefield this turn."
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(graveyard_arrival_batch, module)?)?;
    module.add_function(wrap_pyfunction!(death_exile_arrival_batch, module)?)?;
    module.add("GRAVEYARD_ARRIVAL_BATCH_ABI", 2)
}
