//! Benchmark-only Python boundary around the same resident Rust command.

#[path = "../../examples/support/priority_fixture.rs"]
mod priority_fixture;

use priority_fixture::PriorityWorkload;
use pyo3::{exceptions::PyValueError, prelude::*, types::PyBytes};
use std::{hint::black_box, path::PathBuf};

#[pyclass]
struct ResidentHandoffs {
    fixture: PriorityWorkload,
}

#[pymethods]
impl ResidentHandoffs {
    #[new]
    fn new(submissions: PathBuf, windows: PathBuf, revision: Option<u64>) -> PyResult<Self> {
        Ok(Self {
            fixture: PriorityWorkload::load(&submissions, &windows, revision)
                .map_err(|error| PyValueError::new_err(error.to_string()))?,
        })
    }

    fn revisions(&self) -> Vec<u64> {
        self.fixture.revisions().collect()
    }

    fn execute(&self, py: Python<'_>, revision: u64) -> PyResult<Py<PyBytes>> {
        let receipt = py
            .detach(|| self.fixture.execute(revision))
            .map_err(|error| PyValueError::new_err(error.to_string()))?;
        Ok(PyBytes::new(py, &receipt).unbind())
    }
}

#[pyfunction]
fn probe(py: Python<'_>) -> Py<PyBytes> {
    let payload = py.detach(|| black_box(&[42u8; 250]));
    PyBytes::new(py, payload).unbind()
}

#[pymodule]
fn _priority_handoff_poc(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<ResidentHandoffs>()?;
    module.add_function(wrap_pyfunction!(probe, module)?)?;
    Ok(())
}
