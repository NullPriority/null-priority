use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_narset_plus(text: &str) -> bool {
    text.to_lowercase()
        == "you gain 2 life. add {u}, {r}, or {w}. spend this mana only to cast a noncreature spell."
}

#[pyfunction]
fn native_narset_minus(text: &str) -> bool {
    text.to_lowercase().replace('’', "'")
        == "draw a card, then you may discard a card. when you discard a nonland card this way, narset deals damage equal to that card's mana value to target creature or planeswalker."
}

#[pyfunction]
fn native_narset_discard_damage(nonland: bool, mana_value: i64) -> Option<i64> {
    if nonland && mana_value >= 0 {
        Some(mana_value)
    } else {
        None
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_narset_plus, module)?)?;
    module.add_function(wrap_pyfunction!(native_narset_minus, module)?)?;
    module.add_function(wrap_pyfunction!(native_narset_discard_damage, module)?)?;
    Ok(())
}
