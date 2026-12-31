use crate::sacrifice_source_power;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt};

#[pyfunction]
fn sacrifice_source_power_subject(text: &str) -> Option<String> {
    sacrifice_source_power::source_name(text)
}

#[pyfunction]
fn original_sacrifice_source_power_frame(
    item: &Bound<'_, PyAny>,
    version: &Bound<'_, PyAny>,
    offset: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let context = item.getattr("context")?;
    let resolving = context.call_method1("get", ("currently_resolving",))?;
    let kind = item.getattr("kind")?;
    Ok(version.is_exact_instance_of::<PyInt>()
        && version.eq(1)?
        && offset.is_exact_instance_of::<PyInt>()
        && offset.eq(0)?
        && (kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
        && resolving.is_exact_instance_of::<PyBool>()
        && resolving.is_truthy()?
        && context
            .call_method1("get", ("event",))?
            .eq("permanent.sacrificed")?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(sacrifice_source_power_subject, module)?)?;
    module.add_function(wrap_pyfunction!(
        original_sacrifice_source_power_frame,
        module
    )?)?;
    Ok(())
}
