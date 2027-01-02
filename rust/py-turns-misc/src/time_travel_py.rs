use _np_rules_native::time_travel::{self as inner, Subject};
use pyo3::prelude::*;

#[pyfunction]
fn time_travel(actor: &str, subjects: Vec<Subject>) -> Vec<usize> {
    inner::time_travel(actor, subjects)
}

#[pyfunction]
fn shared_type_recipients(types: Vec<Vec<String>>) -> Vec<usize> {
    inner::shared_type_recipients(types)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(shared_type_recipients, module)?)?;
    module.add("TIME_TRAVEL_ABI", 1)?;
    module.add_function(wrap_pyfunction!(time_travel, module)?)
}
