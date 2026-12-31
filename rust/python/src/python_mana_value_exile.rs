//! Shared threshold and receipt validation for mana-value exile scans.

use std::collections::HashSet;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyInt, PyModule};

#[pyfunction]
fn native_valid_mana_value(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyInt>() && value.ge(0)?)
}

fn scan_summary<'py>(
    threshold: &Bound<'py, PyAny>,
    values: impl IntoIterator<Item = Bound<'py, PyAny>>,
) -> PyResult<(Bound<'py, PyAny>, bool)> {
    if !threshold.is_exact_instance_of::<PyInt>() || !threshold.gt(0)? {
        return Err(PyValueError::new_err(
            "Mana-value scan requires a positive integer threshold",
        ));
    }
    // Record integers are arbitrary precision. Exact Python ints preserve that wire contract
    // without dispatching to arithmetic overrides on user-defined numeric types.
    let mut total = 0i32.into_pyobject(threshold.py())?.into_any();
    let mut complete = false;
    for value in values {
        if !native_valid_mana_value(&value)? {
            return Err(PyValueError::new_err(
                "Mana-value scan requires nonnegative integer results",
            ));
        }
        if complete {
            return Err(PyValueError::new_err(
                "Mana-value scanning continued after reaching its printed total",
            ));
        }
        total = total.call_method1("__add__", (&value,))?;
        complete = total.ge(threshold)?;
    }
    Ok((total, complete))
}

#[pyfunction]
fn native_mana_value_scan_summary<'py>(
    threshold: &Bound<'py, PyAny>,
    schema_version: &Bound<'py, PyAny>,
    cards: Vec<(String, Bound<'py, PyAny>)>,
) -> PyResult<(Bound<'py, PyAny>, bool)> {
    let mut identities = HashSet::with_capacity(cards.len());
    if !schema_version.is_exact_instance_of::<PyInt>()
        || !schema_version.eq(1)?
        || !cards.iter().all(|(id, _)| identities.insert(id.as_str()))
    {
        return Err(PyValueError::new_err(
            "Total mana-value scan requires unique ordered actual exile results and a positive threshold",
        ));
    }
    scan_summary(threshold, cards.into_iter().map(|(_, value)| value))
}

#[pyfunction]
fn native_opponent_total_scan_complete(
    py: Python<'_>,
    values: Vec<i64>,
    threshold: i64,
) -> PyResult<bool> {
    let threshold = threshold.into_pyobject(py)?.into_any();
    let values: Vec<_> = values
        .into_iter()
        .map(|value| value.into_pyobject(py).map(Bound::into_any))
        .collect::<Result<_, _>>()?;
    let (total, complete) = scan_summary(&threshold, values)?;
    total
        .extract::<i64>()
        .map_err(|_| PyValueError::new_err("Mana-value scan overflow"))?;
    Ok(complete)
}

#[pyfunction]
fn is_shuffled_nonland_reveal_cast_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Shuffle your library, then reveal cards from the top of it until you reveal a nonland card. ",
        "Exile that card and put the rest on the bottom of your library in a random order. ",
        "You may cast the exiled card without paying its mana cost."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_shuffled_nonland_reveal_cast_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_valid_mana_value, module)?)?;
    module.add_function(wrap_pyfunction!(native_mana_value_scan_summary, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_total_scan_complete,
        module
    )?)?;
    Ok(())
}
