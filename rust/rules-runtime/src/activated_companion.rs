use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_activated_companion_body(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "Companion — Each permanent card in your starting deck has an activated ability.",
    )
}

#[pyfunction]
fn native_activated_companion_deck_valid(rows: Vec<(bool, bool)>) -> bool {
    rows.iter()
        .all(|(permanent, activated)| !*permanent || *activated)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_activated_companion_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_activated_companion_deck_valid,
        module
    )?)?;
    Ok(())
}
