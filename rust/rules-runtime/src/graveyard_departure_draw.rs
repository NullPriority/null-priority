//! Closed grouped graveyard-visit operands for compositor and usage owners.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString};

type Object<'py> = Bound<'py, PyAny>;
const DRAW_GRAMMAR: &str = r"Whenever (?:a card leaves|one or more cards leave) your graveyard during your turn, draw a card[.]";

fn clause<'py>(
    py: Python<'py>,
    field: &str,
    op: &str,
    value: impl IntoPyObject<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let clause = PyDict::new(py);
    clause.set_item("field", field)?;
    clause.set_item("op", op)?;
    clause.set_item("value", value)?;
    Ok(clause)
}

fn with_owner<'py>(py: Python<'py>, qualified: Bound<'py, PyDict>) -> PyResult<Bound<'py, PyDict>> {
    let condition = PyDict::new(py);
    condition.set_item(
        "all",
        PyList::new(
            py,
            [clause(py, "owner", "eq", "$source.controller")?, qualified],
        )?,
    )?;
    Ok(condition)
}

#[pyfunction]
fn native_creature_graveyard_departure_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    with_owner(
        py,
        clause(py, "types", "contains_any", PyList::new(py, ["creature"])?)?,
    )
}

fn own_turn_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    with_owner(
        py,
        clause(py, "source_controller_is_active_player", "eq", true)?,
    )
}

fn draw_effect(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "draw")?;
    effect.set_item("player", "$controller")?;
    effect.set_item("count", 1)?;
    effect.set_item("private", true)?;
    Ok(effect)
}

#[pyfunction]
fn native_own_turn_graveyard_departure_draw<'py>(
    text: &Object<'py>,
    regex: &Object<'py>,
) -> PyResult<Option<(Bound<'py, PyDict>, Bound<'py, PyDict>)>> {
    if regex
        .call_method1("fullmatch", (DRAW_GRAMMAR, text, regex.getattr("I")?))?
        .is_none()
    {
        return Ok(None);
    }
    let py = text.py();
    Ok(Some((own_turn_condition(py)?, draw_effect(py)?)))
}

fn integer(value: &Object<'_>, expected: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(expected)
}

#[pyfunction]
fn native_validate_graveyard_departure_draw(
    condition: &Object<'_>,
    effect: &Object<'_>,
    limit: &Object<'_>,
) -> PyResult<()> {
    let py = condition.py();
    let exact_limit = PyDict::new(py);
    exact_limit.set_item("schema_version", 1)?;
    exact_limit.set_item("kind", "once_per_turn")?;
    if !condition.eq(own_turn_condition(py)?)?
        || !effect.eq(draw_effect(py)?)?
        || !limit.eq(exact_limit)?
        || !integer(&effect.get_item("count")?, 1)
        || !integer(&limit.get_item("schema_version")?, 1)
        || !effect.get_item("private")?.is_exact_instance_of::<PyBool>()
        || !condition
            .get_item("all")?
            .get_item(1)?
            .get_item("value")?
            .is_exact_instance_of::<PyBool>()
    {
        return Err(PyValueError::new_err(
            "Graveyard departure draw needs the original own-turn lookback, once use, and private result",
        ));
    }
    Ok(())
}

fn string_field(dict: &Bound<'_, PyDict>, key: &str, value: &str) -> PyResult<bool> {
    Ok(dict
        .get_item(key)?
        .is_some_and(|raw| raw.extract::<String>().ok().as_deref() == Some(value)))
}

#[pyfunction]
fn native_grouped_graveyard_counter_subtype(effects: &Object<'_>) -> PyResult<Option<String>> {
    let Ok(effects) = effects.cast::<PyList>() else {
        return Ok(None);
    };
    if effects.len() != 2 {
        return Ok(None);
    }
    let token = effects.get_item(0)?;
    let counter = effects.get_item(1)?;
    let (Ok(token), Ok(counter)) = (token.cast::<PyDict>(), counter.cast::<PyDict>()) else {
        return Ok(None);
    };
    let characteristics = token.get_item("characteristics")?;
    let Some(characteristics) = characteristics
        .as_ref()
        .and_then(|row| row.cast::<PyDict>().ok())
    else {
        return Ok(None);
    };
    if characteristics.len() != 5
        || !characteristics.contains("literal_token_name_version")?
        || !characteristics.contains("colors")?
        || !characteristics.contains("power")?
        || !characteristics.contains("toughness")?
        || !token
            .get_item("quantity")?
            .is_some_and(|value| integer(&value, 1))
        || !string_field(token, "controller", "$controller")?
        || !string_field(counter, "counter", "+1/+1")?
        || !counter
            .get_item("amount")?
            .is_some_and(|value| value.is_exact_instance_of::<PyInt>())
    {
        return Ok(None);
    }
    let type_line = characteristics.get_item("type_line")?;
    let Some(type_line) = type_line.filter(|value| value.is_exact_instance_of::<PyString>()) else {
        return Ok(None);
    };
    Ok(type_line
        .extract::<String>()?
        .strip_prefix("Token Creature — ")
        .map(str::to_owned))
}

#[pyfunction]
fn native_departure_plus_counter_mutagen_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "whenever a creature you control with a +1/+1 counter on it leaves the battlefield, ",
            "create a mutagen token for each +1/+1 counter on it."
        ))
}

#[pyfunction]
fn native_departure_plus_counter_count<'py>(
    snapshot: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyAny>> {
    let Some(value) = snapshot.get_item("+1/+1")? else {
        return Ok(0i64.into_pyobject(snapshot.py())?.into_any());
    };
    if !value.is_exact_instance_of::<PyInt>() || value.lt(1i64)? {
        return Err(PyValueError::new_err(
            "Departure counters require a positive exact count",
        ));
    }
    Ok(value)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_departure_plus_counter_mutagen_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_departure_plus_counter_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_creature_graveyard_departure_condition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_own_turn_graveyard_departure_draw,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_graveyard_departure_draw,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_grouped_graveyard_counter_subtype,
        module
    )?)?;
    Ok(())
}
