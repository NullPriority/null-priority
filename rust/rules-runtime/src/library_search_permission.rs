//! Native search qualifiers and controller-specific search prohibitions.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBool;

#[pyfunction]
fn is_controller_search_prohibition(text: &str) -> bool {
    text.trim_end_matches('.').replace('’', "'").eq_ignore_ascii_case(
        "Spells and abilities your opponents control can't cause their controller to search their library",
    )
}

#[pyfunction]
fn prohibits_resolving_controller_search(
    stack: &Bound<'_, PyAny>,
    searcher: &str,
    library_owner: &str,
) -> PyResult<bool> {
    if searcher != library_owner {
        return Ok(false);
    }
    for item in stack.try_iter()? {
        let item = item?;
        let resolving = item
            .getattr("context")?
            .call_method1("get", ("currently_resolving",))?;
        if resolving.is_exact_instance_of::<PyBool>() && resolving.is_truthy()? {
            let kind = item.getattr("kind")?.extract::<String>()?;
            return Ok(matches!(
                kind.as_str(),
                "spell"
                    | "spell_copy"
                    | "activated_ability"
                    | "activated_ability_copy"
                    | "triggered_ability"
                    | "triggered_ability_copy"
            ) && item.getattr("controller")?.eq(searcher)?);
        }
    }
    Ok(false)
}

#[pyfunction]
fn native_counted_search_colorless_creature(qualifier: &str) -> bool {
    qualifier.eq_ignore_ascii_case("colorless creature")
}

#[pyfunction]
fn decode_counted_search_colorless(selector: &Bound<'_, PyAny>) -> PyResult<Option<bool>> {
    let value = selector.call_method1("get", ("colorless",))?;
    if value.is_exact_instance_of::<PyBool>() && value.is_truthy()? {
        return Ok(Some(true));
    }
    Err(PyValueError::new_err(
        "A colorless search qualifier requires the literal true",
    ))
}

#[pyfunction]
fn native_controlled_land_mana_value_search(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Search your library for a card with mana value less than or equal to the number of lands ",
        "you control, reveal it, put it into your hand, then shuffle.",
    ))
}

#[pyfunction]
fn native_searcher_sacrifice_creature_and_life_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever an opponent searches their library, ",
        "that player sacrifices a creature of their choice and loses 10 life."
    ))
}

#[pyfunction]
fn is_private_opponent_top_two_play_text(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case(concat!(
        "Look at the top two cards of target opponent's library. Exile one of them face down and ",
        "put the other on the bottom of that library. You may play the exiled card for as long as it ",
        "remains exiled, and you may spend mana as though it were mana of any color to cast that spell."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_private_opponent_top_two_play_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_controlled_land_mana_value_search,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(is_controller_search_prohibition, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_counted_search_colorless_creature,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(decode_counted_search_colorless, module)?)?;
    module.add_function(wrap_pyfunction!(
        prohibits_resolving_controller_search,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_searcher_sacrifice_creature_and_life_text,
        module
    )?)?;
    Ok(())
}
