use pyo3::prelude::*;
use pyo3::types::{PyAny, PyModule};

const ALL: u8 = 0b1_1111;
pub(crate) const CAPABILITY: &str = "permanent.destroy.creatures_missing_a_color";
pub(crate) const MECHANIC: &str = "fixed-destruction-creatures-missing-a-color";

#[pyfunction]
pub(crate) fn native_missing_color_destruction_clause(normalized: &str) -> bool {
    matches!(
        normalized,
        "destroy each creature that isn't all colors"
            | "destroy all creatures that aren't all colors"
    )
}

#[pyfunction]
fn native_creature_missing_a_color(colors: Vec<String>) -> bool {
    let present = colors.iter().fold(0, |mask, color| {
        mask | match color.as_str() {
            "W" => 1,
            "U" => 2,
            "B" => 4,
            "R" => 8,
            "G" => 16,
            _ => 0,
        }
    });
    present != ALL
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_missing_color_destruction_clause,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_creature_missing_a_color, module)?)?;
    Ok(())
}
