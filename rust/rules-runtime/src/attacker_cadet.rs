use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_attacker_each_opponent_damage(text: &str) -> bool {
    text.to_lowercase()
        == "whenever a creature you control attacks, that creature deals 1 damage to each opponent."
}

#[pyfunction]
fn native_cadet_then_haste(text: &str) -> bool {
    text.to_lowercase()
        == "create a 2/2 colorless wizard soldier creature token named cadet. then creatures you control gain haste until end of turn."
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_attacker_each_opponent_damage,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_cadet_then_haste, module)?)?;
    Ok(())
}
