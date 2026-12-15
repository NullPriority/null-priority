use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt};

#[pyfunction]
fn matches_departing_attacking_token(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
        "Whenever a creature token you control leaves the battlefield, draw a card if it was attacking. ",
        "Otherwise, each opponent loses 1 life.",
    ))
}

#[pyfunction]
fn departed_creature_token_was_attacking(context: &Bound<'_, PyAny>) -> PyResult<bool> {
    let get = |field| context.call_method1("get", (field,));
    let version = get("permanent_state_version")?;
    let token = get("token")?;
    let attacking = get("permanent_state_attacking")?;
    if !get("event")?.eq("permanent.leave")?
        || !get("from")?.eq("battlefield")?
        || !get("types")?.contains("creature")?
        || !token.is_exact_instance_of::<PyBool>()
        || !token.is_truthy()?
        || !version.is_exact_instance_of::<PyInt>()
        || !version.eq(1)?
        || !attacking.is_exact_instance_of::<PyBool>()
    {
        return Err(PyValueError::new_err(
            "A token departure needs its sealed original attacking state",
        ));
    }
    attacking.is_truthy()
}

#[pyfunction]
fn native_attacking_hand_return_prefix(text: &str) -> Option<String> {
    let (entry, rider) = text.rsplit_once(". ")?;
    if !rider.eq_ignore_ascii_case(
        "Return that creature to your hand at the beginning of the next end step.",
    ) {
        return None;
    }
    Some(format!("{entry}."))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_departing_attacking_token, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_attacking_hand_return_prefix,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        departed_creature_token_was_attacking,
        module
    )?)?;
    Ok(())
}
