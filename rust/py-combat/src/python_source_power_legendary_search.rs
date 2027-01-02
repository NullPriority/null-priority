use crate::source_power_legendary_search as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt};

#[pyfunction]
fn source_power_legendary_search_subject(text: &str) -> Option<String> {
    rules::source_subject(text)
}

#[pyfunction]
fn source_power_legendary_search_maximum<'py>(
    power: &Bound<'py, PyInt>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    if let Ok(small) = power.extract::<u64>() {
        return match rules::inclusive_bound(small) {
            Some(bound) => Ok(Some(bound.into_pyobject(power.py())?.into_any())),
            None => Ok(None),
        };
    }
    if power.gt(0)? {
        Ok(Some(power.sub(1)?))
    } else {
        Ok(None)
    }
}

#[pyfunction]
fn empty_source_power_search_selector(selector: &Bound<'_, PyAny>, field: &str) -> PyResult<bool> {
    if selector.len()? != 1 || !selector.contains(field)? {
        return Ok(false);
    }
    let flag = selector.get_item(field)?;
    Ok(flag.is_exact_instance_of::<PyBool>() && flag.is_truthy()?)
}

#[pyfunction]
fn source_power_legendary_search_frame(item: &Bound<'_, PyAny>) -> PyResult<bool> {
    let kind = item.getattr("kind")?;
    let context = item.getattr("context")?;
    let resolving = context.call_method1("get", ("currently_resolving",))?;
    Ok(
        (kind.eq("activated_ability")? || kind.eq("activated_ability_copy")?)
            && !item.getattr("targets")?.is_truthy()?
            && resolving.is_exact_instance_of::<PyBool>()
            && resolving.is_truthy()?,
    )
}

#[pyfunction]
fn source_power_search_instruction_pointer(pointer: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(pointer.is_exact_instance_of::<PyInt>() && pointer.eq(0)?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        source_power_legendary_search_subject,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_power_legendary_search_maximum,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        empty_source_power_search_selector,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_power_legendary_search_frame,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_power_search_instruction_pointer,
        module
    )?)?;
    Ok(())
}
