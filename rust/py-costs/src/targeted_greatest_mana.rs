use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_targeted_greatest_mana_sacrifice_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("Target opponent sacrifices a creature or planeswalker they control with the greatest mana value among creatures and planeswalkers they control.")
}

#[pyfunction]
fn native_greatest_mana_eligible(rows: Vec<(String, i64, bool)>) -> PyResult<Vec<String>> {
    if rows
        .iter()
        .any(|(reference, mana, _)| reference.is_empty() || *mana < 0)
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Greatest mana-value choices require valid public values",
        ));
    }
    let maximum = rows.iter().map(|(_, mana, _)| *mana).max();
    Ok(rows
        .into_iter()
        .filter_map(|(reference, mana, prohibited)| {
            if Some(mana) == maximum && !prohibited {
                Some(reference)
            } else {
                None
            }
        })
        .collect())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_targeted_greatest_mana_sacrifice_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_greatest_mana_eligible, module)?)?;
    Ok(())
}
