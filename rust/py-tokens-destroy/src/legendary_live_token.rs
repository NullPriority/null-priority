use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_legendary_live_token_shell(shell: &str, quoted: &str) -> Option<String> {
    if quoted.to_lowercase()
        != "beau's power and toughness are each equal to the number of lands you control."
    {
        return None;
    }
    let lower = shell.to_lowercase();
    let needle = "create beau, a legendary blue ox creature token";
    let start = lower.find(needle)?;
    let prefix = &shell[..start];
    let end = start + needle.len();
    if !shell[end..].trim().is_empty() && shell[end..].trim() != "." {
        return None;
    }
    Some(format!(
        "{}create Beau, a legendary 0/0 blue Ox creature token.",
        prefix
    ))
}

#[pyfunction]
fn native_draw_hand_or_graveyard_land_text(body: &str) -> bool {
    body.to_lowercase()
        == "draw a card, then you may put a land card from your hand or graveyard onto the battlefield."
}

#[pyfunction]
fn native_owned_land_choice(
    actor: &str,
    owner: &str,
    zone: &str,
    types: Vec<String>,
    physical: bool,
) -> bool {
    actor == owner
        && matches!(zone, "hand" | "graveyard")
        && physical
        && types.iter().any(|kind| kind == "land")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_legendary_live_token_shell, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_draw_hand_or_graveyard_land_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_owned_land_choice, module)?)?;
    Ok(())
}
