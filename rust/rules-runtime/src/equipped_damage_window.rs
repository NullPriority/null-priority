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

/// Exact closed hand-cast instruction selected by its original combat trigger.
#[pyfunction]
fn native_equipped_damage_hand_cast_result(text: &str) -> Option<&'static str> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    match normalized.as_str() {
        "draw a card, then you may cast a spell from your hand with mana value less than or equal to that damage without paying its mana cost." => {
            Some("draw_then_cast")
        }
        "you may cast an instant or sorcery spell from your hand with mana value less than or equal to that damage without paying its mana cost." => {
            Some("instant_or_sorcery")
        }
        _ => None,
    }
}

#[pyfunction]
fn native_bounded_hand_instant_or_sorcery(spell_types: Vec<String>) -> bool {
    spell_types
        .iter()
        .any(|kind| kind == "instant" || kind == "sorcery")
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
    module.add_function(wrap_pyfunction!(
        native_equipped_damage_hand_cast_result,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_bounded_hand_instant_or_sorcery,
        module
    )?)?;
    Ok(())
}
