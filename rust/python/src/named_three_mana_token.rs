use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_named_three_mana_token_name(
    text: &str,
    regex: &Bound<'_, PyAny>,
) -> PyResult<Option<String>> {
    let matched = regex.call_method1("fullmatch", (
        r#"Create a colorless artifact token named (?P<name>[A-Za-z][A-Za-z' -]*?) with ["“]\{T\}, Sacrifice this token: Add three mana of any one color\.["”]\.?"#,
        text,
        regex.getattr("I")?,
    ))?;
    if matched.is_none() {
        return Ok(None);
    }
    let name: String = matched.get_item("name")?.extract()?;
    Ok(Some(name.trim().to_owned()))
}

#[pyfunction]
fn native_named_three_mana_token_bundles() -> Vec<(char, i64)> {
    "WUBRG".chars().map(|color| (color, 3)).collect()
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_named_three_mana_token_name,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_named_three_mana_token_bundles,
        module
    )?)?;
    Ok(())
}
