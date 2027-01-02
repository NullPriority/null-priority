use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_same_owned_graveyard_creature_destination(normal: &str, alternative: &str) -> bool {
    normal.eq_ignore_ascii_case("Return target creature card from your graveyard to your hand.")
        && alternative.eq_ignore_ascii_case("Return that card to the battlefield.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_same_owned_graveyard_creature_destination,
        module
    )?)?;
    Ok(())
}
