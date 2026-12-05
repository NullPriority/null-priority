use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_opponent_block_control(text: &str) -> bool {
    text.to_lowercase()
        == "creatures your opponents control block this turn if able, and you choose how those creatures block."
}

#[pyfunction]
fn native_latest_block_controller(rows: Vec<(u64, bool)>) -> Option<usize> {
    rows.into_iter()
        .enumerate()
        .filter(|(_, (_, active))| *active)
        .max_by_key(|(index, (timestamp, _))| (*timestamp, *index))
        .map(|(index, _)| index)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_opponent_block_control, module)?)?;
    module.add_function(wrap_pyfunction!(native_latest_block_controller, module)?)?;
    Ok(())
}
