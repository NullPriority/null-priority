//! One source-pinned counter threshold used at cast announcement and stack recheck.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString, PyTuple};

type Object<'py> = Bound<'py, PyAny>;
const FIELD: &str = "source_threshold_cast_counter";
const RECEIPT: &str = "source_threshold_cast_origin";
const COUNTER: &str = "+1/+1";
const COLOURS: &[(&str, &str)] = &[
    ("white", "W"),
    ("blue", "U"),
    ("black", "B"),
    ("red", "R"),
    ("green", "G"),
];
const GRAMMAR: &str = r"Whenever you cast a (?P<color>white|blue|black|red|green) spell, if (?P<source>.+?) has fewer than (?P<bound>one|two|three|four|five|six|seven|eight|nine|[1-9]) \+1/\+1 counters? on it, put a \+1/\+1 counter on (?P<recipient>.+?)[.]";

fn integer(value: &Object<'_>, number: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(number)
}

fn exact_text(value: &Object<'_>) -> Option<String> {
    value
        .is_exact_instance_of::<PyString>()
        .then(|| value.extract::<String>().ok())
        .flatten()
}

fn true_literal(value: &Object<'_>) -> bool {
    value.is_exact_instance_of::<PyBool>() && value.extract::<bool>().ok() == Some(true)
}

fn condition<'py>(py: Python<'py>, color: &str, bound: i64) -> PyResult<Bound<'py, PyDict>> {
    let payload = PyDict::new(py);
    payload.set_item("schema_version", 1)?;
    payload.set_item("color", color)?;
    payload.set_item("bound", bound)?;
    let result = PyDict::new(py);
    result.set_item("field", FIELD)?;
    result.set_item("op", "truthy")?;
    result.set_item("value", true)?;
    result.set_item(FIELD, payload)?;
    Ok(result)
}

fn placement(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "place_counters")?;
    effect.set_item("card", "$source.zone_object")?;
    effect.set_item("counter", COUNTER)?;
    effect.set_item("amount", 1)?;
    effect.set_item("source", "$source")?;
    Ok(effect)
}

#[pyfunction]
fn native_source_threshold_grammar<'py>(
    line: &Object<'py>,
    card_name: &Object<'py>,
    regex: &Object<'py>,
    source_subject: &Object<'py>,
    generate_count: &Object<'py>,
) -> PyResult<Option<(Bound<'py, PyDict>, Bound<'py, PyDict>)>> {
    let found = regex.call_method1("fullmatch", (GRAMMAR, line, regex.getattr("I")?))?;
    if found.is_none() {
        return Ok(None);
    }
    let py = line.py();
    let kwargs = PyDict::new(py);
    kwargs.set_item("card_name", card_name)?;
    let receiver = found.get_item("recipient")?;
    let is_pronoun = receiver.extract::<String>()?.eq_ignore_ascii_case("it");
    if !source_subject
        .call((found.get_item("source")?,), Some(&kwargs))?
        .is_truthy()?
        || (!is_pronoun
            && !source_subject
                .call((receiver,), Some(&kwargs))?
                .is_truthy()?)
    {
        return Ok(None);
    }
    let requested = found.get_item("color")?.extract::<String>()?;
    let Some((_, color)) = COLOURS
        .iter()
        .find(|(name, _)| name.eq_ignore_ascii_case(&requested))
    else {
        return Ok(None);
    };
    let amount = generate_count
        .call1((found.get_item("bound")?,))?
        .extract()?;
    Ok(Some((condition(py, color, amount)?, placement(py)?)))
}

fn decode_condition(value: &Object<'_>) -> PyResult<(String, i64)> {
    let invalid = || {
        PyValueError::new_err(
            "The source counter threshold requires one exact colored spell operand",
        )
    };
    let fields = value.cast::<PyDict>().map_err(|_| invalid())?;
    let raw = fields.get_item(FIELD)?.ok_or_else(invalid)?;
    let payload = raw.cast::<PyDict>().map_err(|_| invalid())?;
    let version = payload.get_item("schema_version")?.ok_or_else(invalid)?;
    let maximum = payload.get_item("bound")?.ok_or_else(invalid)?;
    let word = payload.get_item("color")?.ok_or_else(invalid)?;
    let (Some(color), Some(bound)) = (exact_text(&word), maximum.extract::<i64>().ok()) else {
        return Err(invalid());
    };
    if !COLOURS.iter().any(|(_, symbol)| *symbol == color.as_str())
        || !(1..=9).contains(&bound)
        || !integer(&maximum, bound)
        || !integer(&version, 1)
        || !fields.get_item("value")?.as_ref().is_some_and(true_literal)
        || !value.eq(condition(value.py(), &color, bound)?)?
    {
        return Err(invalid());
    }
    Ok((color, bound))
}

fn text_field(mapping: &Object<'_>, key: &str) -> PyResult<Option<String>> {
    let value = mapping.call_method1("get", (key,))?;
    Ok(exact_text(&value).filter(|word| !word.is_empty()))
}

fn choices_have_color(values: &Object<'_>, color: &str) -> PyResult<bool> {
    if let Ok(tuple) = values.cast::<PyTuple>() {
        tuple.contains(color)
    } else if let Ok(list) = values.cast::<PyList>() {
        list.contains(color)
    } else {
        Ok(false)
    }
}

#[pyfunction]
fn native_source_threshold_cast_matches(
    condition: &Object<'_>,
    source: &Object<'_>,
    context: &Object<'_>,
) -> PyResult<bool> {
    let (color, bound) = decode_condition(condition)?;
    if !source.getattr("zone")?.eq("battlefield")?
        || source.getattr("phased_out")?.is_truthy()?
        || text_field(context, "stack")?.is_none()
        || text_field(context, "to")?.as_deref() != Some("stack")
        || !choices_have_color(&context.call_method1("get", ("colors",))?, &color)?
    {
        return Ok(false);
    }
    let Some(cast_actor) = text_field(context, "controller")? else {
        return Ok(false);
    };
    if let Some(event) = text_field(context, "event")? {
        let record = context.call_method1("get", (RECEIPT,))?;
        let Ok(record) = record.cast::<PyDict>() else {
            return Ok(false);
        };
        let logical = source.getattr("logical_object_id")?.extract::<String>()?;
        if event != "spell.cast"
            || record.len() != 3
            || !record
                .get_item("schema_version")?
                .is_some_and(|value| integer(&value, 1))
            || text_field(record.as_any(), "logical_object_id")?.as_deref()
                != Some(logical.as_str())
            || text_field(context, "source_logical_object_id")?.as_deref() != Some(logical.as_str())
            || text_field(record.as_any(), "observer")?.as_deref() != Some(cast_actor.as_str())
            || text_field(context, "intervening_condition_controller")?.as_deref()
                != Some(cast_actor.as_str())
        {
            return Ok(false);
        }
    } else if !source.getattr("controller")?.eq(cast_actor)? {
        return Ok(false);
    }
    let quantity = source
        .getattr("counters")?
        .call_method1("get", (COUNTER, 0))?;
    if !quantity.is_exact_instance_of::<PyInt>() || quantity.lt(0)? {
        return Err(PyValueError::new_err(
            "The source counter threshold requires a nonnegative present count",
        ));
    }
    quantity.lt(bound)
}

#[pyfunction]
fn native_source_threshold_receipt<'py>(
    py: Python<'py>,
    logical_id: &str,
    observer: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let origin = PyDict::new(py);
    origin.set_item("schema_version", 1)?;
    origin.set_item("logical_object_id", logical_id)?;
    origin.set_item("observer", observer)?;
    let result = PyDict::new(py);
    result.set_item(RECEIPT, origin)?;
    result.set_item("intervening_condition_controller", observer)?;
    result.set_item("source_logical_object_id", logical_id)?;
    Ok(result)
}

#[pyfunction]
fn native_validate_source_threshold_program(
    condition: &Object<'_>,
    effect: &Object<'_>,
) -> PyResult<()> {
    decode_condition(condition)?;
    if !effect.eq(placement(effect.py())?)? || !integer(&effect.get_item("amount")?, 1) {
        return Err(PyValueError::new_err(
            "The source counter threshold needs one self counter on its exact original source",
        ));
    }
    Ok(())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_source_threshold_grammar, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_source_threshold_cast_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_source_threshold_receipt, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_source_threshold_program,
        module
    )?)?;
    Ok(())
}
