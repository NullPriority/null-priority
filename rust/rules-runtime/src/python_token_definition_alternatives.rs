use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyString, PyTuple};

const OLD_COPIABLE_FIELDS: &[&str] = &[
    "name",
    "characteristics",
    "copy_of",
    "copy_source_zone",
    "copy_snapshot",
    "aura_target_ref",
    "battle_protector",
    "_creation_type_line",
];

#[pyfunction]
fn matches_token_definition_alternatives(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
        "If you would create one or more tokens, you may instead create that many ",
        "2/2 green Cat creature tokens with haste or that many 3/1 green Dog creature tokens with vigilance.",
    ))
}

#[pyfunction]
fn selected_token_definition_outcome(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyString>()
        && matches!(
            value.extract::<String>()?.as_str(),
            "cat" | "dog" | "unchanged",
        ))
}

#[pyfunction]
fn native_substitute_all_token_definitions<'py>(
    py: Python<'py>,
    members: &Bound<'py, PyAny>,
    name: &str,
    characteristics: &Bound<'py, PyAny>,
    handler: &str,
    source: &str,
) -> PyResult<Vec<Bound<'py, PyDict>>> {
    let error = || {
        PyValueError::new_err(
            "Token alternatives require a nonempty event of exact positive creation members",
        )
    };
    let mut out = Vec::new();
    for member in members.try_iter()? {
        let member = member?;
        let quantity = member.call_method1("get", ("quantity",))?;
        if !quantity.is_exact_instance_of::<PyInt>() || !quantity.gt(0)? {
            return Err(error());
        }
        let row = PyDict::new(py);
        for entry in member.call_method0("items")?.try_iter()? {
            let pair = entry?.cast_into::<PyTuple>()?;
            let key = pair.get_item(0)?;
            let key_str: String = key.extract()?;
            if !OLD_COPIABLE_FIELDS.contains(&key_str.as_str()) {
                row.set_item(key, pair.get_item(1)?)?;
            }
        }
        let component = PyDict::new(py);
        component.set_item("handler_id", handler)?;
        component.set_item("source", source)?;
        component.set_item("quantity", quantity)?;
        row.set_item("name", name)?;
        row.set_item("characteristics", characteristics)?;
        row.set_item("replacement_component", component)?;
        out.push(row);
    }
    if out.is_empty() {
        Err(error())
    } else {
        Ok(out)
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        matches_token_definition_alternatives,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(selected_token_definition_outcome, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_substitute_all_token_definitions,
        module
    )?)?;
    Ok(())
}
