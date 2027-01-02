use _np_rules_native::revealed_land_hand as inner;
use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_revealed_land_hand_subtype(text: &str) -> Option<String> {
    inner::native_revealed_land_hand_subtype(text)
}

#[pyfunction]
fn native_top_six_graveyard(text: &str) -> Option<&'static str> {
    inner::native_top_six_graveyard(text)
}

#[pyfunction]
fn native_revealed_land_hand_pairs(rows: Vec<(bool, bool, bool)>) -> Vec<(usize, usize)> {
    inner::native_revealed_land_hand_pairs(rows)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_top_six_graveyard, module)?)?;
    module.add_function(wrap_pyfunction!(native_revealed_land_hand_subtype, module)?)?;
    module.add_function(wrap_pyfunction!(native_revealed_land_hand_pairs, module)?)?;
    Ok(())
}
