use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_life_gained_reanimation_body(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Return up to one target creature card with mana value X or less from your graveyard to the battlefield, ",
        "where X is the amount of life you gained this turn."
    ))
}

#[pyfunction]
fn native_mandatory_life_gained_reanimation_body(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Return target creature card with mana value X or less from your graveyard to the battlefield, ",
        "where X is the amount of life you gained this turn."
    ))
}

#[pyfunction]
fn native_life_gain_for_mana_value(mana_value: f64) -> Option<i64> {
    if !mana_value.is_finite() || !(0.0..(i64::MAX as f64)).contains(&mana_value) {
        return None;
    }
    Some(mana_value.ceil() as i64)
}

#[pyfunction]
fn native_positive_life_gain_for_mana_value(mana_value: f64) -> Option<i64> {
    native_life_gain_for_mana_value(mana_value).map(|value| value.max(1))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_mandatory_life_gained_reanimation_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_life_gain_for_mana_value, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_life_gained_reanimation_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_positive_life_gain_for_mana_value,
        module
    )?)?;
    Ok(())
}
