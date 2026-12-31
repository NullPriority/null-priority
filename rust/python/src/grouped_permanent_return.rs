use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_grouped_permanent_return_hand_text(normalized: &str) -> bool {
    normalized
        == concat!(
            "each player sacrifices a creature or planeswalker of their choice. ",
            "if you sacrificed a permanent this way, you may return another permanent card ",
            "from your graveyard to your hand."
        )
}

#[pyfunction]
fn native_grouped_return_commit_version(choice_version: u8) -> Option<u8> {
    match choice_version {
        9 => Some(6),
        10 => Some(7),
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_grouped_permanent_return_hand_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_grouped_return_commit_version,
        module
    )?)?;
    Ok(())
}
