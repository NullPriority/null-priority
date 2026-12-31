use _np_rules_native::owner_bottom_batch::{Group, groups};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

#[pyfunction]
fn owner_bottom_batch(
    seats: Vec<String>,
    rows: Vec<(String, String, bool)>,
    answers: Vec<Vec<String>>,
) -> PyResult<(Vec<Group>, Vec<String>)> {
    groups(seats, rows, answers).map_err(PyValueError::new_err)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(owner_bottom_batch, module)?)
}
