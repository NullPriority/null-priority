use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_death_toughness_return_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("return up to one other target creature card with lesser toughness from your graveyard to your hand.")
}

#[pyfunction]
fn native_death_toughness_return_matches(
    target: &str,
    occurrence: &str,
    target_toughness: i64,
    death_toughness: i64,
) -> bool {
    !target.is_empty()
        && !occurrence.is_empty()
        && target != occurrence
        && target_toughness < death_toughness
}

#[pyfunction]
fn native_death_toughness_shape(
    effects: &str,
    expected_effects: &str,
    schema: &str,
    expected_schema: &str,
    mechanics: Vec<String>,
) -> bool {
    effects == expected_effects
        && schema == expected_schema
        && [
            "death-toughness-owned-graveyard-return",
            "return-to-owner-hand",
            "cr-115-targets",
        ]
        .iter()
        .all(|required| mechanics.iter().any(|item| item.as_str() == *required))
}
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_death_toughness_return_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_death_toughness_return_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_death_toughness_shape, module)?)?;
    Ok(())
}
