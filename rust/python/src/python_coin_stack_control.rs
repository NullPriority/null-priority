use crate::coin_stack_control;
use pyo3::prelude::*;
use pyo3::types::PyInt;

#[pyfunction]
fn matches_coin_stack_control(text: &str) -> bool {
    coin_stack_control::matches_spell(text)
}

#[pyfunction]
fn coin_stack_control_step(value: &Bound<'_, PyAny>) -> PyResult<u8> {
    if !value.is_exact_instance_of::<PyInt>() {
        return Ok(0);
    }
    Ok(match value.extract::<u8>() {
        Ok(1) => 1,
        Ok(2) => 2,
        _ => 0,
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_coin_stack_control, module)?)?;
    module.add_function(wrap_pyfunction!(coin_stack_control_step, module)?)?;
    Ok(())
}
