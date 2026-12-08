use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_tap_mill_turn_play_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("Mill a card. You may play that card this turn.")
        || text.eq_ignore_ascii_case("Mill one card. You may play that card this turn.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_tap_mill_turn_play_body, module)?)?;
    Ok(())
}
