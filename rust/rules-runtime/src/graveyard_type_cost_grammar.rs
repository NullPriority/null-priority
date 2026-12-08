use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_graveyard_type_cost_clause(text: &str) -> Option<String> {
    let normalized = text.to_ascii_lowercase();
    let normalized = normalized.strip_suffix('.').unwrap_or(&normalized);
    let clause = normalized.strip_prefix("this spell costs {")?;
    let (amount, condition) = clause.split_once("} less to cast as long as there are ")?;
    if amount.is_empty()
        || amount.starts_with('0')
        || !amount.bytes().all(|value| value.is_ascii_digit())
        || !matches!(
            condition,
            "four or more card types among cards in your graveyard"
                | "4 or more card types among cards in your graveyard"
        )
    {
        return None;
    }
    Some(format!(
        "This spell costs {{{amount}}} less to cast if there are four or more card types among cards in your graveyard."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_graveyard_type_cost_clause, module)?)?;
    Ok(())
}
