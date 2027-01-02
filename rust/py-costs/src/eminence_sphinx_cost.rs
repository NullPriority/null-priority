use pyo3::prelude::*;
use pyo3::types::PyModule;

use np_python_bridge::python_scalar_bridge::{Value, exact_fields, exact_int, get, map};

#[pyfunction]
fn native_eminence_sphinx_cost_body(text: &str) -> Option<String> {
    parse_eminence_subtype_source(text, "sphinx")
}

pub(crate) fn parse_eminence_subtype_source(text: &str, subtype: &str) -> Option<String> {
    let lower = text.to_ascii_lowercase();
    let body = lower.strip_prefix("eminence — as long as ")?;
    let suffix = format!(
        " is in the command zone or on the battlefield, other {subtype} spells you cast cost {{1}} less to cast."
    );
    let source = body.strip_suffix(suffix.as_str())?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyfunction]
fn native_eminence_sphinx_applies(
    source_id: &str,
    spell_id: &str,
    subtypes: Vec<String>,
    face_down: bool,
) -> bool {
    native_eminence_other_subtype_applies(source_id, spell_id, subtypes, "sphinx", face_down)
}

#[pyfunction]
fn native_eminence_other_subtype_applies(
    source: &str,
    spell: &str,
    subtypes: Vec<String>,
    subtype: &str,
    face_down: bool,
) -> bool {
    !source.is_empty()
        && !spell.is_empty()
        && source != spell
        && !face_down
        && subtypes
            .iter()
            .any(|value| value.eq_ignore_ascii_case(subtype))
}

#[pyfunction]
fn native_eminence_subtype_descriptor(
    value: &Value<'_>,
    handler: &str,
    subtype: &str,
) -> PyResult<bool> {
    Ok(map(value)?
        && exact_fields(
            value,
            &["handler_id", "schema_version", "event", "subtype", "amount"],
        )?
        && exact_int(&get(value, "schema_version")?, 1)?
        && exact_int(&get(value, "amount")?, 1)?
        && get(value, "handler_id")?.eq(handler)?
        && get(value, "event")?.eq("cast.cost.modify")?
        && get(value, "subtype")?.eq(subtype)?)
}

#[pyfunction]
fn native_sphinx_mill_cast_body(text: &str) -> bool {
    text.to_ascii_lowercase()
        == "each player mills that many cards. for each player, you may cast a card that player milled this way without paying its mana cost."
}

#[pyfunction]
fn native_sphinx_attack_trigger(text: &str) -> bool {
    text.to_ascii_lowercase()
        == "whenever one or more sphinxes you control attack, each player mills that many cards. for each player, you may cast a card that player milled this way without paying its mana cost."
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_eminence_sphinx_cost_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_eminence_sphinx_applies, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_eminence_other_subtype_applies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_eminence_subtype_descriptor,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_sphinx_mill_cast_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_sphinx_attack_trigger, module)?)?;
    Ok(())
}
