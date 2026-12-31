use crate::plot_cost_reduction as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt};

#[pyfunction]
fn parse_plot_cost_reduction(text: &str) -> Option<u64> {
    rules::amount(text)
}

#[pyfunction]
fn reduce_plot_generic_requirement(requirement: u64, discounts: Vec<u64>) -> u64 {
    rules::reduce(requirement, discounts)
}

#[pyfunction]
fn plot_cost_reduction_descriptor(
    value: &Bound<'_, PyAny>,
    handler: &str,
    event: &str,
    admission_key: &str,
) -> PyResult<u64> {
    let read = |key| value.call_method1("get", (key,));
    let version = read("schema_version")?;
    let requires_complete = read(admission_key)?;
    let amount = read("generic")?;
    let invalid = || {
        PyValueError::new_err(
            "Plot price reduction requires one positive generic static descriptor",
        )
    };
    if value.len()? != 5
        || !read("handler_id")?.eq(handler)?
        || !read("event")?.eq(event)?
        || !version.is_exact_instance_of::<PyInt>()
        || !version.eq(1)?
        || !requires_complete.is_exact_instance_of::<PyBool>()
        || !requires_complete.is_truthy()?
        || !amount.is_exact_instance_of::<PyInt>()
        || !amount.gt(0)?
    {
        return Err(invalid());
    }
    amount.extract().map_err(|_| invalid())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(parse_plot_cost_reduction, module)?)?;
    module.add_function(wrap_pyfunction!(reduce_plot_generic_requirement, module)?)?;
    module.add_function(wrap_pyfunction!(plot_cost_reduction_descriptor, module)?)?;
    Ok(())
}
