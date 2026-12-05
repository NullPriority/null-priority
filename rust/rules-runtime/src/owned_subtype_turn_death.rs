use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_owned_subtype_turn_death_draw(text: &str) -> Option<String> {
    let normalized = text.to_ascii_lowercase();
    let prefix = "whenever a ";
    let suffix = " you control dies during your turn, you draw cards equal to its power.";
    let subtype = normalized.strip_prefix(prefix)?.strip_suffix(suffix)?;
    if subtype.is_empty()
        || !subtype
            .bytes()
            .all(|b| b.is_ascii_alphabetic() || b == b'\'' || b == b'-')
    {
        return None;
    }
    Some(subtype.to_owned())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_owned_subtype_turn_death_draw,
        module
    )?)?;
    Ok(())
}
