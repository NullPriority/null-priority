//! Benchmark-only Python boundary around the resident Rust command (`null-priority-pyo3-poc`).
//!
//! - **Owns**: The `_priority_handoff_poc` PyO3 `cdylib` microbenchmark harness measuring
//!   GIL-detached resident command handoff overhead.
//! - **Consumers**: Local/benchmark scripts only; never shipped in production runtime paths.
//! - **Permitted dependencies**: `null-priority-game-api`, `pyo3` (`extension-module`),
//!   `serde`, `serde_json`, and `tempfile`.
//! - **Public entry points**: `_priority_handoff_poc` Python module (`ResidentHandoffs`, `probe`).
//! - **Invariants**: Benchmark-only surface; reuses `examples/support/priority_fixture.rs`
//!   verbatim without altering authoritative game semantics.
//! - **Exact focused tests**: `cargo check -p null-priority-pyo3-poc`.
//! - **Compatibility contracts**: Rust 2024 edition targeting MSRV 1.101; `cdylib` named
//!   `_priority_handoff_poc` (non-production benchmark artifact).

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
