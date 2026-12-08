use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_level_up_granted_attack(text: &str) -> bool {
    text.to_lowercase()
        == "whenever this creature attacks, double the number of +1/+1 counters on it. then if it has power 10 or greater, draw a card."
}

#[pyfunction]
fn native_level_up_power_qualifies(power: i64) -> bool {
    power >= 10
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_level_up_granted_attack, module)?)?;
    module.add_function(wrap_pyfunction!(native_level_up_power_qualifies, module)?)?;
    Ok(())
}
