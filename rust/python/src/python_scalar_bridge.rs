//! Existing Python-object and error boundaries shared by native scalar owners.

use pyo3::call::PyCallArgs;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

pub(super) type Value<'py> = Bound<'py, PyAny>;
pub(super) type Optional<'py> = PyResult<Option<Value<'py>>>;

const QUERY_AMOUNT: &str = "quorune.query_effect_amount_model";

macro_rules! fields {
    ($py:expr, $($key:literal => $value:expr),* $(,)?) => {{
        let value = pyo3::types::PyDict::new($py);
        $(value.set_item($key, $value)?;)*
        value
    }};
}

pub(super) fn string<'py>(py: Python<'py>, value: &str) -> Value<'py> {
    PyString::new(py, value).into_any()
}

pub(super) fn attr<'py>(py: Python<'py>, module: &str, name: &str) -> PyResult<Value<'py>> {
    py.import(module)?.getattr(name)
}

pub(super) fn call<'py>(
    py: Python<'py>,
    module: &str,
    name: &str,
    args: impl PyCallArgs<'py>,
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<Value<'py>> {
    attr(py, module, name)?.call(args, kwargs)
}

pub(super) fn tuple<'py>(py: Python<'py>, values: &[Value<'py>]) -> PyResult<Value<'py>> {
    Ok(PyTuple::new(py, values)?.into_any())
}

pub(super) fn values<'py>(value: &Value<'py>) -> PyResult<Vec<Value<'py>>> {
    value.try_iter()?.collect()
}

pub(super) fn optional(value: Value<'_>) -> Option<Value<'_>> {
    (!value.is_none()).then_some(value)
}

pub(super) fn get<'py>(mapping: &Value<'py>, key: &str) -> PyResult<Value<'py>> {
    mapping.call_method1("get", (key,))
}

pub(super) fn get_string(mapping: &Value<'_>, key: &str) -> PyResult<Option<String>> {
    let value = get(mapping, key)?;
    if value.is_instance_of::<PyString>() {
        return Ok(Some(value.extract()?));
    }
    Ok(None)
}

pub(super) fn map(value: &Value<'_>) -> PyResult<bool> {
    value.is_instance(&attr(value.py(), "collections.abc", "Mapping")?)
}

pub(super) fn sequence(value: &Value<'_>) -> bool {
    value.is_instance_of::<PyList>() || value.is_instance_of::<PyTuple>()
}

pub(super) fn dict_copy<'py>(value: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    Ok(value
        .py()
        .import("builtins")?
        .getattr("dict")?
        .call1((value,))?
        .cast_into::<PyDict>()?)
}

pub(super) fn frozen_map<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "quorune.replacement.immutable",
        "FrozenMap",
        (value,),
        None,
    )
}

pub(super) fn exact_fields(value: &Value<'_>, fields: &[&str]) -> PyResult<bool> {
    if value.len()? != fields.len() {
        return Ok(false);
    }
    for field in fields {
        if !value.contains(field)? {
            return Ok(false);
        }
    }
    Ok(true)
}

pub(super) fn exact_int(value: &Value<'_>, target: i64) -> PyResult<bool> {
    Ok(value
        .get_type()
        .is(&value.py().get_type::<pyo3::types::PyInt>())
        && value.eq(target)?)
}

pub(super) fn truth(value: &Value<'_>) -> PyResult<bool> {
    value.is_truthy()
}

pub(super) fn query_amount_error(py: Python<'_>, reason: &str) -> PyErr {
    match attr(py, QUERY_AMOUNT, "PublicQueryAmountError").and_then(|error| error.call1((reason,)))
    {
        Ok(error) => PyErr::from_value(error),
        Err(error) => error,
    }
}

pub(super) fn wrap_query_error(py: Python<'_>, cause: PyErr, message: Option<&str>) -> PyErr {
    let wrapped = match message {
        Some(message) => query_amount_error(py, message),
        None => match cause.value(py).str() {
            Ok(message) => match message.to_str() {
                Ok(message) => query_amount_error(py, message),
                Err(error) => return error,
            },
            Err(error) => return error,
        },
    };
    wrapped.set_cause(py, Some(cause));
    wrapped
}

pub(super) use fields;

pub(super) fn project_children<'py>(
    value: &Value<'py>,
    mapping: bool,
    mut child: impl FnMut(&Value<'py>, Option<&Value<'py>>) -> PyResult<Value<'py>>,
) -> PyResult<Value<'py>> {
    let py = value.py();
    if mapping {
        let result = PyDict::new(py);
        for pair in value.call_method0("items")?.try_iter()? {
            let pair = pair?;
            let key = pair.get_item(0)?;
            result.set_item(&key, child(&pair.get_item(1)?, Some(&key))?)?;
        }
        return Ok(result.into_any());
    }
    if sequence(value) {
        let results = value
            .try_iter()?
            .map(|item| child(&item?, None))
            .collect::<PyResult<Vec<_>>>()?;
        return value.get_type().call1((PyList::new(py, results)?,));
    }
    call(py, "copy", "deepcopy", (value,), None)
}
