use pyo3::prelude::*;
use pyo3::types::PyModule;

pub(crate) const CAPABILITY: &str = "permanent.destroy.creatures_missing_a_color";
pub(crate) const MECHANIC: &str = "fixed-destruction-creatures-missing-a-color";

#[pyfunction]
pub fn native_missing_color_destruction_clause(normalized: &str) -> bool {
    matches!(
        normalized,
        "destroy each creature that isn't all colors"
            | "destroy all creatures that aren't all colors"
    )
}

#[pyfunction]
pub fn native_creature_missing_a_color(colors: Vec<String>) -> bool {
    _np_rules_native::color_deficiency_destruction::is_missing_a_color(
        colors.iter().map(String::as_str),
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_missing_color_destruction_clause,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_creature_missing_a_color, module)?)?;
    Ok(())
}
