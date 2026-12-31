use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyString};

#[pyfunction]
fn matches_first_tap_untap(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").replace('’', "'").eq_ignore_ascii_case(concat!(
        "Whenever a creature you control becomes tapped during your turn, if it's the first time ",
        "that creature has become tapped this turn, untap it.",
    ))
}

#[pyfunction]
fn native_validate_tapped_fact(event: &Bound<'_, PyAny>) -> PyResult<()> {
    let actor = event.getattr("actor")?;
    let subject = event.getattr("object_incarnation")?;
    let amount = event.getattr("amount")?;
    if !actor.is_exact_instance_of::<PyString>()
        || !actor.is_truthy()?
        || !subject.is_exact_instance_of::<PyString>()
        || !subject.is_truthy()?
        || !amount.is_exact_instance_of::<PyInt>()
        || !amount.eq(0)?
        || !event.getattr("target")?.is_none()
        || !event.getattr("target_kind")?.is_none()
        || !event.getattr("target_object_incarnation")?.is_none()
        || !event.getattr("origin")?.is_none()
        || event.getattr("types")?.is_truthy()?
    {
        return Err(PyValueError::new_err(
            "A tap-history fact needs exactly its current permanent incarnation and actor",
        ));
    }
    Ok(())
}

#[pyfunction]
fn first_committed_tap_occurrence(context: &Bound<'_, PyAny>, field: &str) -> PyResult<bool> {
    let get = |key| context.call_method1("get", (key,));
    let first = get(field)?;
    Ok(get("event")?.eq("permanent.tap")?
        && get("types")?.contains("creature")?
        && first.is_exact_instance_of::<PyBool>()
        && first.is_truthy()?
        && get("active_player")?.eq(get("controller")?)?)
}

#[pyfunction]
fn native_granted_untap_counters_life_draw_body(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("put two +1/+1 counters on it, then you gain 2 life and draw a card.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_granted_untap_counters_life_draw_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(matches_first_tap_untap, module)?)?;
    module.add_function(wrap_pyfunction!(native_validate_tapped_fact, module)?)?;
    module.add_function(wrap_pyfunction!(first_committed_tap_occurrence, module)?)?;
    Ok(())
}
