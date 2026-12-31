use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_first_cast_reveal(text: &str) -> bool {
    text.to_lowercase().replace('’', "'")
        == "whenever you cast your first spell each turn, reveal the top card of your library. you may cast it without paying its mana cost if it's a spell with lesser mana value. if you don't cast it, put it into your hand."
}

#[pyfunction]
fn native_revealed_card_is_less(card_mana: i64, spell_mana: i64, nonland: bool) -> bool {
    card_mana >= 0 && spell_mana >= 0 && nonland && card_mana < spell_mana
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_first_cast_reveal, module)?)?;
    module.add_function(wrap_pyfunction!(native_revealed_card_is_less, module)?)?;
    Ok(())
}
