use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_mythos_keep_paid_colors(text: &str) -> bool {
    text.to_lowercase()
        == "each player chooses an artifact, a creature, an enchantment, and a planeswalker from among the nonland permanents they control, then sacrifices the rest. if {b}{r} was spent to cast this spell, you choose the permanents for each player instead."
}

#[pyfunction]
fn native_mythos_controller_chooses(black: u64, red: u64) -> bool {
    black > 0 && red > 0
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_mythos_keep_paid_colors, module)?)?;
    module.add_function(wrap_pyfunction!(native_mythos_controller_chooses, module)?)?;
    Ok(())
}
