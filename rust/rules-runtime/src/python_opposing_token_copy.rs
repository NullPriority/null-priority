use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyString};

#[pyfunction]
fn matches_opposing_token_copy(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('’', "'")
        .eq_ignore_ascii_case(concat!(
            "Whenever one or more tokens your opponents control enter, for each of them, ",
            "create a tapped token that's a copy of it. This ability triggers only once each turn.",
        ))
}

#[pyfunction]
fn opposing_token_copy_group(context: &Bound<'_, PyAny>, controller: &str) -> PyResult<String> {
    let get = |key| context.call_method1("get", (key,));
    let token = get("token")?;
    let owner = get("controller")?;
    let group = get("opposing_copy_token_creation_batch")?;
    let event_id = get("event_id")?;
    let batch = if !group.is_none() {
        group
    } else if !event_id.is_none() {
        event_id
    } else {
        get("card_object_identity")?
    };
    if !token.is_exact_instance_of::<PyBool>()
        || !token.is_truthy()?
        || !owner.is_exact_instance_of::<PyString>()
        || !owner.is_truthy()?
        || owner.eq(controller)?
        || !batch.is_exact_instance_of::<PyString>()
        || !batch.is_truthy()?
    {
        return Err(PyValueError::new_err(
            "An opposing token copy needs its exact committed entry group",
        ));
    }
    batch.extract()
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_opposing_token_copy, module)?)?;
    module.add_function(wrap_pyfunction!(opposing_token_copy_group, module)?)?;
    Ok(())
}
