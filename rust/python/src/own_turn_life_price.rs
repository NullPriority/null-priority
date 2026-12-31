//! Closed selectors for a once-per-own-turn mana-value life alternative.
use pyo3::prelude::*;

#[pyfunction]
fn own_turn_life_price_scope(material: &str) -> Option<&'static str> {
    let subject = material
        .strip_prefix("once during each of your turns, you may cast ")?
        .strip_suffix(" by paying life equal to its mana value rather than paying its mana cost")?;
    match subject {
        "an enchantment spell" => Some("own_turn_enchantment_life"),
        "a spell from your hand" => Some("own_turn_hand_life"),
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(own_turn_life_price_scope, module)?)?;
    Ok(())
}
