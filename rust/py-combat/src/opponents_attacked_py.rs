use _np_rules_native::opponents_attacked::{Declaration, count_opponents};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

#[pyfunction]
fn opponents_attacked(controller: &str, declarations: Vec<Declaration>) -> PyResult<usize> {
    count_opponents(controller, declarations).map_err(PyValueError::new_err)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(opponents_attacked, module)?)
}
