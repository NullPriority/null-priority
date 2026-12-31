use _np_rules_native::triggered_mana_variants::{self as inner, Funding};
use pyo3::prelude::*;
use pyo3::types::PyFrozenSet;

#[pyfunction]
pub fn matches_controller_nonland_tap_mana(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever you tap a nonland permanent for mana, ",
        "add one mana of any type that permanent produced."
    ))
}

#[pyfunction]
pub fn is_nonland_mana_permanent(types: &Bound<'_, PyFrozenSet>) -> PyResult<bool> {
    Ok(!types.contains("land")?)
}

#[pyfunction]
pub fn triggered_mana_choices(rows: Vec<Vec<Funding>>) -> Option<Vec<Vec<usize>>> {
    inner::triggered_mana_choices(rows)
}
