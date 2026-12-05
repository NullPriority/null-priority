use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_ertai_entry_mode(text: &str) -> Option<u8> {
    let text = text.to_lowercase();
    if text
        == "counter target spell, activated ability, or triggered ability. its controller draws a card."
    {
        Some(1)
    } else if text
        == "destroy another target creature or planeswalker. its controller draws a card."
    {
        Some(2)
    } else {
        None
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_ertai_entry_mode, module)?)?;
    Ok(())
}
