use pyo3::prelude::*;
use pyo3::types::PyModule;

/// The admitted self-entry payment and its separately targeted reflexive result.
#[pyfunction]
fn native_entry_opponents_destroy_reflexive_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("You may pay {2}. When you do, for each opponent, destroy up to one target creature or planeswalker that player controls.")
}

#[pyfunction]
fn native_entry_opponents_destroy_child_matches(version: u8, actual: &str, expected: &str) -> bool {
    version == 2 && actual == expected
}

#[pyfunction]
fn native_entry_opponents_destroy_parent_matches(
    event: &str,
    zone: &str,
    ability: &str,
    has_condition: bool,
    has_handlers: bool,
    has_cost: bool,
    kind: &str,
    generic: u32,
    other_mana: u32,
) -> bool {
    event == "permanent.enter.self"
        && zone == "battlefield"
        && ability.starts_with("trigger:")
        && !has_condition
        && !has_handlers
        && !has_cost
        && kind == "mana"
        && generic == 2
        && other_mana == 0
}
#[pyfunction]
fn native_surveil_return_body(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case(
        "Surveil 4. When you do, you may return target nonland permanent an opponent controls to its owner's hand.",
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_surveil_return_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_opponents_destroy_reflexive_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_opponents_destroy_child_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_opponents_destroy_parent_matches,
        module
    )?)?;
    Ok(())
}
