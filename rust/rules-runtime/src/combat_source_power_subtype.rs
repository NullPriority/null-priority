use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_combat_source_power_subtype_body(text: &str) -> Option<String> {
    let normalized = text.to_ascii_lowercase();
    let prefix = "put a number of +1/+1 counters equal to ";
    let suffix = "'s power on up to one other target creature. that creature becomes a mutant in addition to its other types.";
    let source = normalized.strip_prefix(prefix)?.strip_suffix(suffix)?;
    if source.trim() != source || source.is_empty() {
        return None;
    }
    Some(source.to_owned())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_combat_source_power_subtype_body,
        module
    )?)?;
    Ok(())
}
