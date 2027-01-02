use crate::counter_power_tax as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt};

#[pyfunction]
fn matches_counter_power_tax(text: &str) -> bool {
    rules::matches_result(text)
}

#[pyfunction]
fn counter_power_tax_frame(item: &Bound<'_, PyAny>, offset: &Bound<'_, PyAny>) -> PyResult<bool> {
    let kind = item.getattr("kind")?;
    let context = item.getattr("context")?;
    let resolving = context.call_method1("get", ("currently_resolving",))?;
    Ok(offset.is_exact_instance_of::<PyInt>()
        && offset.eq(0)?
        && (kind.eq("spell")? || kind.eq("spell_copy")?)
        && resolving.is_exact_instance_of::<PyBool>()
        && resolving.is_truthy()?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_counter_power_tax, module)?)?;
    module.add_function(wrap_pyfunction!(counter_power_tax_frame, module)?)?;
    Ok(())
}
