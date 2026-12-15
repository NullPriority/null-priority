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
fn native_shared_target_royal_role(text: &str) -> Option<(&'static str, &'static str)> {
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let (grant, attachment) = text.split_once(". ")?;
    const GRANT: &str = "Target creature you control gains hexproof until end of turn";
    if !grant.eq_ignore_ascii_case(GRANT)
        || !attachment.eq_ignore_ascii_case("Create a Royal Role token attached to that creature.")
    {
        return None;
    }
    Some((
        "Target creature you control gains hexproof until end of turn.",
        "Create a Royal Role token attached to target creature you control.",
    ))
}

#[pyfunction]
fn native_shared_target_monster_role(text: &str) -> Option<(&'static str, &'static str)> {
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let (grant, attachment) = text.split_once(". ")?;
    if !grant.eq_ignore_ascii_case("Target creature gets +2/+0 until end of turn")
        || !attachment.eq_ignore_ascii_case("Create a Monster Role token attached to it.")
    {
        return None;
    }
    Some((
        "Target creature gets +2/+0 until end of turn.",
        "Create a Monster Role token attached to target creature.",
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

#[pyfunction]
fn native_created_token_haste_prefix(text: &str) -> Option<(String, bool)> {
    let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let (creation, grant) = normalized.rsplit_once(". ")?;
    if !creation
        .get(..7)
        .is_some_and(|prefix| prefix.eq_ignore_ascii_case("create "))
    {
        return None;
    }
    let singular = match grant.to_ascii_lowercase().as_str() {
        "it gains haste until end of turn." | "that token gains haste until end of turn." => true,
        "they gain haste until end of turn." | "those tokens gain haste until end of turn." => {
            false
        }
        _ => return None,
    };
    Some((format!("{creation}."), singular))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        matches_token_definition_alternatives,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(selected_token_definition_outcome, module)?)?;
    module.add_function(wrap_pyfunction!(native_created_token_haste_prefix, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_substitute_all_token_definitions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_shared_target_royal_role, module)?)?;
    module.add_function(wrap_pyfunction!(native_shared_target_monster_role, module)?)?;
    Ok(())
}
