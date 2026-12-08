use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_enduring_story_threshold(rows: Vec<(bool, bool, bool)>) -> bool {
    rows.iter()
        .filter(|(artifact, legendary, saga)| *artifact || *legendary || *saga)
        .take(3)
        .count()
        >= 3
}

#[pyfunction]
fn native_enduring_story_dwarf_multiplier(text: &str) -> bool {
    text.eq_ignore_ascii_case("As long as you have an enduring story, if a triggered ability of a Dwarf you control triggers, that ability triggers an additional time.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_enduring_story_threshold, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_enduring_story_dwarf_multiplier,
        module
    )?)?;
    Ok(())
}
