//! Closed damage quantity operands for ordinary and live named-counter modifiers.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyString};

type Object<'py> = Bound<'py, PyAny>;
const COUNTER_KIND: &str = "source_named_counter_damage_bonus";
const HANDLER: &str = "replacement.damage.quantity.v2";
const PATTERN: &str = r"If a source you control would deal damage to an opponent or a permanent an opponent controls, (?:it|that source) deals that much damage plus an amount(?: of damage)? equal to the number of (?P<counter>[a-z]+(?:[ -][a-z]+)*) counters on this (?:artifact|creature|enchantment|permanent) instead[.]?";

fn value_error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn exact_integer(value: &Object<'_>, literal: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(literal)
}

fn counter_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let condition = PyDict::new(py);
    condition.set_item("source_controller_relation", "source_controller")?;
    condition.set_item("target_controller_relation", "opponent")?;
    for field in [
        "target_kinds",
        "source_types_all",
        "source_types_any",
        "source_colors_all",
        "target_types_all",
    ] {
        condition.set_item(field, PyList::empty(py))?;
    }
    condition.set_item("combat", py.None())?;
    condition.set_item("exclude_source_ref", false)?;
    Ok(condition)
}

#[pyfunction]
fn native_source_counter_damage_descriptor<'py>(
    text: &Object<'py>,
    regex: &Object<'py>,
    normalize: &Object<'py>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let matched = regex.call_method1("fullmatch", (PATTERN, text, regex.getattr("I")?))?;
    if matched.is_none() {
        return Ok(None);
    }
    let py = text.py();
    let counter = normalize.call1((matched.get_item("counter")?,))?;
    let additional = PyDict::new(py);
    additional.set_item("kind", COUNTER_KIND)?;
    additional.set_item("schema_version", 1)?;
    additional.set_item("name", counter)?;
    let modification = PyDict::new(py);
    modification.set_item("multiplier", 1)?;
    modification.set_item("additional", additional)?;
    let descriptor = PyDict::new(py);
    descriptor.set_item("handler_id", HANDLER)?;
    descriptor.set_item("schema_version", 2)?;
    descriptor.set_item("event", "damage")?;
    descriptor.set_item("condition", counter_condition(py)?)?;
    descriptor.set_item("modification", modification)?;
    Ok(Some(descriptor))
}

#[pyfunction]
fn native_decode_damage_quantity<'py>(
    modification: &Object<'py>,
    envelope_version: &Object<'py>,
    condition: &Object<'py>,
    handler: &str,
    schema_version: u8,
    normalize: &Object<'py>,
) -> PyResult<(Object<'py>, Object<'py>, Option<String>)> {
    let multiplier = modification.get_item("multiplier")?;
    let addition = modification.get_item("additional")?;
    if !multiplier.is_exact_instance_of::<PyInt>() || multiplier.lt(1)? {
        return Err(value_error("Damage multiplier must be a positive integer"));
    }
    if let Ok(named) = addition.cast::<PyDict>() {
        if schema_version == 2 && handler == HANDLER {
            let counter =
                counter_amount(named, envelope_version, condition, &multiplier, normalize)?;
            return Ok((
                multiplier,
                0i64.into_pyobject(modification.py())?.into_any(),
                Some(counter),
            ));
        }
    }
    let v2 = schema_version == 2;
    if !addition.is_exact_instance_of::<PyInt>() || addition.lt(if v2 { 1 } else { 0 })? {
        return Err(value_error(if v2 {
            "V2 additive damage must be a positive integer"
        } else {
            "Additional damage must be a nonnegative integer"
        }));
    }
    if !v2 && multiplier.eq(1)? && addition.eq(0)? {
        return Err(value_error("A damage replacement must change the amount"));
    }
    Ok((multiplier, addition, None))
}

fn counter_amount(
    named: &Bound<'_, PyDict>,
    envelope_version: &Object<'_>,
    condition: &Object<'_>,
    multiplier: &Object<'_>,
    normalize: &Object<'_>,
) -> PyResult<String> {
    let invalid = || {
        value_error(
            "A source counter bonus requires one named counter and the original opponent scope",
        )
    };
    if named.len() != 3
        || !exact_integer(envelope_version, 2)
        || !exact_integer(multiplier, 1)
        || !named
            .get_item("kind")?
            .is_some_and(|value| value.extract::<String>().ok().as_deref() == Some(COUNTER_KIND))
        || !named
            .get_item("schema_version")?
            .is_some_and(|value| exact_integer(&value, 1))
        || !condition.eq(counter_condition(condition.py())?)?
        || !condition
            .get_item("exclude_source_ref")?
            .is_exact_instance_of::<pyo3::types::PyBool>()
    {
        return Err(invalid());
    }
    let Some(counter) = named.get_item("name")? else {
        return Err(invalid());
    };
    if !counter.is_exact_instance_of::<PyString>()
        || counter.extract::<String>()?.trim().is_empty()
        || !counter.eq(normalize.call1((&counter,))?)?
    {
        return Err(invalid());
    }
    counter.extract()
}

#[pyfunction]
fn native_source_counter_damage_amount<'py>(
    counter: &str,
    snapshot: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    if snapshot.is_none() {
        return Err(value_error(
            "A damage bonus must read counters from its active modifier source",
        ));
    }
    let value = snapshot.call_method1("get", (counter, 0))?;
    if !value.is_exact_instance_of::<PyInt>() || value.lt(0)? {
        return Err(value_error(
            "The modifier source counter count is malformed",
        ));
    }
    Ok((!value.eq(0)?).then_some(value))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_source_counter_damage_descriptor,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_decode_damage_quantity, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_source_counter_damage_amount,
        module
    )?)?;
    Ok(())
}
