use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_token_attack_exile_trigger(text: &str) -> bool {
    text.to_lowercase()
        == "whenever one or more tokens you control attack a player, exile the top card of your library. during any turn you attacked with a token, you may play that card."
}

#[pyfunction]
fn native_has_token_attack(rows: Vec<(bool, bool)>) -> bool {
    rows.into_iter()
        .any(|(actor_matches, was_token)| actor_matches && was_token)
}

#[pyfunction]
fn native_graveyard_scaled_mobilize_text(text: &str) -> bool {
    let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let material = normalized.strip_suffix('.').unwrap_or(&normalized);
    material.eq_ignore_ascii_case(
        "mobilize x, where x is the number of creature cards in your graveyard",
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_graveyard_scaled_mobilize_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_token_attack_exile_trigger, module)?)?;
    module.add_function(wrap_pyfunction!(native_has_token_attack, module)?)?;
    Ok(())
}
