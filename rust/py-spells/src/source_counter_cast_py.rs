use _np_rules_native::source_counter_cast::{
    CAPABILITY, CAST_EVENT_CAPABILITY, CAST_PATTERN, CONDITION_FIELDS, FIELD,
    is_canonical_counter_name,
};
use np_python_bridge::python_recursion::RecursiveCall;
use pyo3::exceptions::{PyAttributeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple, PyType};

fn mapping_type(py: Python<'_>) -> PyResult<Bound<'_, PyType>> {
    py.import("collections.abc")?
        .getattr("Mapping")?
        .cast_into()
        .map_err(Into::into)
}

fn invalid_name() -> PyErr {
    PyValueError::new_err("Cast comparison requires one canonical public counter name")
}

#[pyfunction]
fn validate_source_counter_cast(
    counter: &Bound<'_, PyAny>,
    version: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if !version.is_exact_instance_of::<PyInt>() || !version.eq(1)? {
        return Err(invalid_name());
    }
    let valid = counter
        .cast_exact::<PyString>()
        .ok()
        .and_then(|value| value.to_str().ok())
        .is_some_and(is_canonical_counter_name);
    if !valid {
        return Err(invalid_name());
    }
    Ok(())
}

#[pyfunction]
fn wire_source_counter_cast<'py>(counter: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyDict>> {
    let value = PyDict::new(counter.py());
    value.set_item("field", FIELD)?;
    value.set_item("op", "truthy")?;
    value.set_item("value", true)?;
    value.set_item("schema_version", 1)?;
    value.set_item("counter", counter)?;
    Ok(value)
}

fn decode_condition<'py>(
    condition: &Bound<'py, PyAny>,
    mapping: &Bound<'py, PyType>,
) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)> {
    let closed = || PyValueError::new_err("Cast-source counter condition fields are closed");
    if !condition.is_instance(mapping)? {
        return Err(closed());
    }
    let keys = condition.py().get_type::<PySet>().call1((condition,))?;
    if keys.len()? != CONDITION_FIELDS.len() {
        return Err(closed());
    }
    for key in CONDITION_FIELDS {
        if !keys.contains(key)? {
            return Err(closed());
        }
    }
    if !condition.get_item("field")?.eq(FIELD)? || !condition.get_item("op")?.eq("truthy")? {
        return Err(closed());
    }
    let value = condition.get_item("value")?;
    if !value.is_exact_instance_of::<PyBool>() || !value.is_truthy()? {
        return Err(closed());
    }
    let counter = condition.get_item("counter")?;
    let version = condition.get_item("schema_version")?;
    validate_source_counter_cast(&counter, &version)?;
    Ok((counter, version))
}

#[pyfunction]
fn decode_source_counter_cast<'py>(
    condition: &Bound<'py, PyAny>,
) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)> {
    decode_condition(condition, &mapping_type(condition.py())?)
}

#[pyfunction]
fn parse_source_counter_cast<'py>(
    text: &Bound<'py, PyAny>,
    fullmatch: &Bound<'py, PyAny>,
) -> PyResult<Option<(String, Bound<'py, PyAny>)>> {
    // Use the existing compiler regex service for the same Unicode case
    // rules, pattern caching and match object behavior as the v1 grammar.
    let matched = fullmatch.call1((CAST_PATTERN, text, 2))?;
    if matched.is_none() {
        return Ok(None);
    }
    let normalized = matched.get_item("counter")?.call_method0("casefold")?;
    let words = normalized.call_method0("split")?;
    let counter: String = PyString::new(text.py(), " ")
        .call_method1("join", (words,))?
        .extract()?;
    if !is_canonical_counter_name(&counter) {
        return Ok(None);
    }
    Ok(Some((counter, matched.get_item("body")?)))
}

#[pyfunction]
fn source_counter_cast_matches(
    counter: &Bound<'_, PyAny>,
    source: &Bound<'_, PyAny>,
    context: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let counters = match source.getattr("counters") {
        Ok(value) => value,
        Err(error) if error.is_instance_of::<PyAttributeError>(source.py()) => {
            source.py().None().into_bound(source.py())
        }
        Err(error) => return Err(error),
    };
    let value = context.call_method1("get", ("mana_value",))?;
    let mapping = mapping_type(source.py())?;
    if !counters.is_instance(&mapping)? {
        return Err(PyValueError::new_err(
            "Source counter information is unavailable",
        ));
    }
    let count = counters.call_method1("get", (counter, 0))?;
    if !count.is_exact_instance_of::<PyInt>()
        || count.lt(0)?
        || !(value.is_exact_instance_of::<PyInt>() || value.is_exact_instance_of::<PyFloat>())
        || !value.extract::<f64>()?.is_finite()
        || value.lt(0)?
    {
        return Err(PyValueError::new_err(
            "Cast comparison needs nonnegative represented numeric facts",
        ));
    }
    // Python's mixed int/float equality compares large integers exactly.
    value.eq(count)
}

fn visit_condition<'py>(
    value: &Bound<'py, PyAny>,
    program: &Bound<'py, PyAny>,
    mapping: &Bound<'py, PyType>,
) -> PyResult<bool> {
    let _recursion = RecursiveCall::enter(
        value.py(),
        c" while walking a source-counter cast condition",
    )?;
    let mut found = false;
    if value.is_instance(mapping)? {
        if value.call_method1("get", ("field",))?.eq(FIELD)? {
            decode_condition(value, mapping)?;
            if !program.getattr("event")?.eq("spell.cast")?
                || !program.getattr("active_zone")?.eq("battlefield")?
            {
                return Err(PyValueError::new_err(
                    "Counter comparison requires a battlefield cast subscription",
                ));
            }
            found = true;
        }
        for child in value.call_method0("values")?.try_iter()? {
            found |= visit_condition(&child?, program, mapping)?;
        }
    } else if value.is_instance_of::<PyList>() || value.is_instance_of::<PyTuple>() {
        for child in value.try_iter()? {
            found |= visit_condition(&child?, program, mapping)?;
        }
    }
    Ok(found)
}

#[pyfunction]
fn source_counter_cast_runtime_dependencies<'py>(
    program: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = program.py();
    if visit_condition(
        &program.getattr("event_condition")?,
        program,
        &mapping_type(py)?,
    )? {
        PyTuple::new(py, [CAPABILITY, CAST_EVENT_CAPABILITY])
    } else {
        Ok(PyTuple::empty(py))
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("SOURCE_COUNTER_CAST_FIELD", FIELD)?;
    module.add("SOURCE_COUNTER_CAST_CAPABILITY", CAPABILITY)?;
    module.add(
        "SOURCE_COUNTER_CAST_EVENT_CAPABILITY",
        CAST_EVENT_CAPABILITY,
    )?;
    module.add_function(wrap_pyfunction!(validate_source_counter_cast, module)?)?;
    module.add_function(wrap_pyfunction!(wire_source_counter_cast, module)?)?;
    module.add_function(wrap_pyfunction!(decode_source_counter_cast, module)?)?;
    module.add_function(wrap_pyfunction!(parse_source_counter_cast, module)?)?;
    module.add_function(wrap_pyfunction!(source_counter_cast_matches, module)?)?;
    module.add_function(wrap_pyfunction!(
        source_counter_cast_runtime_dependencies,
        module
    )?)?;
    Ok(())
}
