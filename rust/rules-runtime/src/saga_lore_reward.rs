use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_saga_lore_reward_text(
    body: &str,
    names: Vec<String>,
    regex: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let matched = regex.call_method1("fullmatch", (
        r"You may remove a lore counter from each of any number of Sagas you control\. Put a \+1/\+1 counter on (?P<source>.+?) for each lore counter removed this way\.",
        body,
        regex.getattr("I")?,
    ))?;
    if matched.is_none() {
        return Ok(false);
    }
    let source: String = matched.get_item("source")?.extract()?;
    let source = source.to_lowercase();
    Ok(source == "this creature" || names.iter().any(|name| name.to_lowercase() == source))
}

#[pyfunction]
fn native_can_harvest_saga_lore(subtypes: Vec<String>, lore_counters: i64) -> bool {
    lore_counters > 0 && subtypes.iter().any(|subtype| subtype == "saga")
}

#[pyfunction]
fn native_saga_lore_reward_count(removed: Vec<i64>, exact_source_live: bool) -> PyResult<i64> {
    if removed.iter().any(|value| !matches!(*value, 0 | 1)) {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Each selected Saga can contribute no more than one committed lore removal",
        ));
    }
    Ok(if exact_source_live {
        removed.into_iter().sum()
    } else {
        0
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_saga_lore_reward_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_can_harvest_saga_lore, module)?)?;
    module.add_function(wrap_pyfunction!(native_saga_lore_reward_count, module)?)?;
    Ok(())
}
