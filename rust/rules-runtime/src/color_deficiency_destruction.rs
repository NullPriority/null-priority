const ALL: u8 = 0b1_1111;
#[cfg(feature = "python")]
pub(crate) const CAPABILITY: &str = "permanent.destroy.creatures_missing_a_color";
#[cfg(feature = "python")]
pub(crate) const MECHANIC: &str = "fixed-destruction-creatures-missing-a-color";

pub(crate) fn is_missing_a_color<'a>(colors: impl IntoIterator<Item = &'a str>) -> bool {
    let present = colors.into_iter().fold(0u8, |mask, color| {
        mask | match color {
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

#[cfg(feature = "python")]
use pyo3::prelude::*;
#[cfg(feature = "python")]
use pyo3::types::PyModule;

#[cfg(feature = "python")]
#[pyfunction]
pub(crate) fn native_missing_color_destruction_clause(normalized: &str) -> bool {
    matches!(
        normalized,
        "destroy each creature that isn't all colors"
            | "destroy all creatures that aren't all colors"
    )
}

#[cfg(feature = "python")]
#[pyfunction]
fn native_creature_missing_a_color(colors: Vec<String>) -> bool {
    is_missing_a_color(colors.iter().map(String::as_str))
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_missing_color_destruction_clause,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_creature_missing_a_color, module)?)?;
    Ok(())
}
