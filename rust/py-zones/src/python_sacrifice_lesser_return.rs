use crate::sacrifice_lesser_return as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyFloat, PyInt};

#[pyfunction]
fn matches_sacrifice_lesser_return(text: &str) -> bool {
    rules::matches_return(text)
}

#[pyfunction]
fn sacrificed_creature_return_ceiling(context: &Bound<'_, PyAny>) -> PyResult<f64> {
    let get = |field| context.call_method1("get", (field,));
    let mana = get("mana_value")?;
    let invalid = || {
        PyValueError::new_err(
            "The return requires the sealed original sacrificed creature mana value",
        )
    };
    if !get("types")?.contains("creature")?
        || !get("from")?.eq("battlefield")?
        || !(mana.is_exact_instance_of::<PyInt>() || mana.is_exact_instance_of::<PyFloat>())
    {
        return Err(invalid());
    }
    rules::ceiling(mana.extract()?).ok_or_else(invalid)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_sacrifice_lesser_return, module)?)?;
    module.add_function(wrap_pyfunction!(
        sacrificed_creature_return_ceiling,
        module
    )?)?;
    Ok(())
}
