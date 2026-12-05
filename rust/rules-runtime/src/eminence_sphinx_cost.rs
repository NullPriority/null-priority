use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_eminence_sphinx_cost_body(text: &str) -> Option<String> {
    let lower = text.to_ascii_lowercase();
    let body = lower.strip_prefix("eminence — as long as ")?;
    let source=body.strip_suffix(" is in the command zone or on the battlefield, other sphinx spells you cast cost {1} less to cast.")?;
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
    !source_id.is_empty()
        && !spell_id.is_empty()
        && source_id != spell_id
        && !face_down
        && subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("sphinx"))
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
    module.add_function(wrap_pyfunction!(native_sphinx_mill_cast_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_sphinx_attack_trigger, module)?)?;
    Ok(())
}
