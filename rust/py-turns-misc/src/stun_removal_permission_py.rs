use _np_rules_native::stun_removal_permission as inner;
use pyo3::prelude::*;

#[pyfunction]
fn matches_stun_removal_restriction(text: &str) -> bool {
    inner::matches_stun_removal_restriction(text)
}

#[pyfunction]
fn stun_removal_prohibited(controller: &str, sources: Vec<String>) -> bool {
    inner::stun_removal_prohibited(controller, sources)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_stun_removal_restriction, module)?)?;
    module.add_function(wrap_pyfunction!(stun_removal_prohibited, module)?)?;
    Ok(())
}
