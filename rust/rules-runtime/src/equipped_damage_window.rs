use pyo3::prelude::*;
use pyo3::types::PyModule;

const EQUIPPED_WINDOW: &str = "look at that many cards from the top of your library. you may exile a nonland card from among them. put the rest on the bottom of your library in a random order. you may cast the exiled card without paying its mana cost.";

#[pyfunction]
fn native_equipped_damage_window_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(EQUIPPED_WINDOW)
}

/// Distinguish the two sources of the same private library instruction.
#[pyfunction]
fn native_damage_window_route(event: &str, zone: &str, granted_only: bool) -> Option<&'static str> {
    match (event, zone, granted_only) {
        ("damage.dealt.self", "battlefield", true) => Some("granted"),
        ("damage.dealt", "battlefield", false) => Some("equipped"),
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_equipped_damage_window_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_damage_window_route, module)?)?;
    Ok(())
}
