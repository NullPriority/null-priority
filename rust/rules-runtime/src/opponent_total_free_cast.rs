use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_opponent_total_exile_only_body(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Each opponent exiles cards from the top of their library until that player has ",
        "exiled cards with total mana value 20 or greater."
    ))
}

#[pyfunction]
fn native_opponent_total_free_cast_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("Each opponent exiles cards from the top of their library until they have exiled cards with total mana value 5 or greater this way. Until end of turn, you may cast cards exiled this way without paying their mana costs.")
}

#[pyfunction]
fn native_opponent_nonland_free_cast_body(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Target opponent exiles cards from the top of their library until they exile a nonland card. ",
        "Until end of turn, you may cast that card without paying its mana cost.",
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_opponent_total_exile_only_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_total_free_cast_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_nonland_free_cast_body,
        module
    )?)?;
    Ok(())
}
