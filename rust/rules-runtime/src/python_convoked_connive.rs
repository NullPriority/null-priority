use crate::convoked_connive as rules;
use pyo3::prelude::*;

#[pyfunction]
fn matches_convoked_connive_result(text: &str) -> bool {
    rules::matches_result(text)
}

#[pyfunction]
fn convoked_connive_receipt_refs(paid: Vec<String>, committed: Vec<String>) -> bool {
    rules::distinct_paid_refs(&paid, &committed)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_convoked_connive_result, module)?)?;
    module.add_function(wrap_pyfunction!(convoked_connive_receipt_refs, module)?)?;
    Ok(())
}
