use crate::first_cast_cascade as rules;
use pyo3::prelude::*;
use pyo3::types::PyBool;

#[pyfunction]
fn ordinary_first_cast_cascade_text(text: &str) -> bool {
    rules::matches_grant(text)
}

#[pyfunction]
fn ordinary_first_cast_cascade_flag(value: &Bound<'_, PyAny>) -> bool {
    value.is_exact_instance_of::<PyBool>()
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(ordinary_first_cast_cascade_text, module)?)?;
    module.add_function(wrap_pyfunction!(ordinary_first_cast_cascade_flag, module)?)?;
    Ok(())
}
