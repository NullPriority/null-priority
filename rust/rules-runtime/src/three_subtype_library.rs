use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_three_subtype_private_selection(text: &str) -> bool {
    text.eq_ignore_ascii_case("Look at the top six cards of your library. You may reveal an Angel card, a Demon card, and/or a Dragon card from among them and put them into your hand. Put the rest on the bottom of your library in a random order.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_three_subtype_private_selection,
        module
    )?)?;
    Ok(())
}
