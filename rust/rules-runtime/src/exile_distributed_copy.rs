use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_exile_distributed_copy_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("Exile target nonland permanent. Each player other than its controller creates a token that's a copy of it.")
}

#[pyfunction]
fn native_exile_copy_recipients(apnap: Vec<String>, excluded: &str) -> PyResult<Vec<String>> {
    if excluded.is_empty()
        || !apnap.iter().any(|s| s == excluded)
        || apnap.iter().any(|s| s.is_empty())
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Copy recipients require the original current controller",
        ));
    }
    let mut seen = std::collections::HashSet::new();
    if apnap.iter().any(|s| !seen.insert(s.clone())) {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Copy recipient seats must be distinct",
        ));
    }
    Ok(apnap.into_iter().filter(|s| s != excluded).collect())
}

#[pyfunction]
fn native_exile_copy_shape(
    effects: &str,
    expected_effects: &str,
    schema: &str,
    expected_schema: &str,
    mechanics: Vec<String>,
) -> bool {
    effects == expected_effects
        && schema == expected_schema
        && ["exile-distributed-copies", "exile", "cr-115-targets"]
            .iter()
            .all(|required| mechanics.iter().any(|item| item.as_str() == *required))
}
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_exile_distributed_copy_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_exile_copy_recipients, module)?)?;
    module.add_function(wrap_pyfunction!(native_exile_copy_shape, module)?)?;
    Ok(())
}
