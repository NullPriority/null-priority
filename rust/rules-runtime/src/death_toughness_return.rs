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
#[pyfunction]
fn native_source_or_flying_death_lesser_mana_value_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever this creature or another creature you control with flying dies, ",
        "return another target creature card with lesser mana value from your graveyard to the battlefield."
    ))
}

#[pyfunction]
fn native_death_lesser_mana_value_matches(
    target: &str,
    occurrence: &str,
    target_mana_value: f64,
    death_mana_value: f64,
) -> bool {
    !target.is_empty()
        && !occurrence.is_empty()
        && target != occurrence
        && target_mana_value.is_finite()
        && death_mana_value.is_finite()
        && target_mana_value >= 0.0
        && target_mana_value < death_mana_value
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_source_or_flying_death_lesser_mana_value_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_death_lesser_mana_value_matches,
        module
    )?)?;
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
