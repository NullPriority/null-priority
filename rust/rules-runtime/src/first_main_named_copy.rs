use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_first_main_named_copy_body(text: &str) -> Option<(String, String)> {
    let lowered = text.to_ascii_lowercase();
    let body = lowered.strip_prefix("until your next turn, ")?;
    let (subject,tail)=body.split_once(" becomes a copy of up to one target creature on the battlefield or creature card in a graveyard, except his name is ")?;
    let name = tail.strip_suffix(" and he's a legendary human mercenary villain creature.")?;
    if subject.trim() != subject || subject.is_empty() || name.trim() != name || name.is_empty() {
        return None;
    }
    Some((subject.to_owned(), name.to_owned()))
}

#[pyfunction]
fn native_first_main_copy_shape(
    effects: &str,
    expected_effects: &str,
    schema: &str,
    expected_schema: &str,
    mechanics: Vec<String>,
) -> bool {
    effects == expected_effects
        && schema == expected_schema
        && mechanics
            .iter()
            .any(|m| m == "first-main-named-public-creature-copy")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_first_main_named_copy_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_first_main_copy_shape, module)?)?;
    Ok(())
}
