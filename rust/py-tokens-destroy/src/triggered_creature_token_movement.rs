//! Closed permission for an actual controller-triggered creature-token move.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt};

type Object<'py> = Bound<'py, PyAny>;
const FRAGMENT: &str = "triggered_token_move_prohibition";
const TEXT: &str = "triggered abilities you control can't cause you to sacrifice or exile creature tokens you control.";

#[pyfunction]
fn native_triggered_token_protection_text(text: &str) -> bool {
    let body = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('’', "'");
    body.eq_ignore_ascii_case(TEXT)
}

#[pyfunction]
fn native_triggered_token_protection_fragment(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let value = PyDict::new(py);
    value.set_item("kind", FRAGMENT)?;
    value.set_item("schema_version", 1)?;
    Ok(value)
}

#[pyfunction]
fn native_validate_triggered_token_protection_fragment(value: &Object<'_>) -> PyResult<()> {
    let version = value.call_method1("get", ("schema_version",))?;
    if !version.is_exact_instance_of::<PyInt>()
        || !version.eq(1i64)?
        || !value.eq(native_triggered_token_protection_fragment(value.py())?)?
    {
        return Err(PyValueError::new_err(
            "Triggered token protection requires its original closed static fragment",
        ));
    }
    Ok(())
}

#[pyfunction]
fn native_triggered_token_move_cause_kind(kind: &str, resolving: &Object<'_>) -> PyResult<bool> {
    Ok(
        matches!(kind, "triggered_ability" | "triggered_ability_copy")
            && resolving.is_exact_instance_of::<PyBool>()
            && resolving.is_truthy()?,
    )
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn native_triggered_creature_token_move_subject(
    trigger_controller: &str,
    actor: &str,
    card_controller: &str,
    card_zone: &str,
    card_is_token: bool,
    phased_out: bool,
    destination: &str,
    sacrifice: bool,
    types: &Object<'_>,
) -> PyResult<bool> {
    if trigger_controller != actor
        || actor != card_controller
        || card_zone != "battlefield"
        || !card_is_token
        || phased_out
        || !(sacrifice || destination == "exile")
    {
        return Ok(false);
    }
    types.contains("creature")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_triggered_token_protection_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_triggered_token_protection_fragment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_triggered_token_protection_fragment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_triggered_token_move_cause_kind,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_triggered_creature_token_move_subject,
        module
    )?)?;
    Ok(())
}
