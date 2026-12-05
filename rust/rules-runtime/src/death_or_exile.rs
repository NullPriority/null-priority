use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_other_creature_death_or_exile(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest = lower.strip_prefix(
        "whenever another creature you control dies or is put into exile, put a +1/+1 counter on ",
    )?;
    let source = rest.strip_suffix(" and you gain 1 life.")?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyfunction]
fn native_self_power_death_or_exile(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest = lower.strip_prefix("when ")?;
    let source=rest.strip_suffix(" dies or is put into exile while its power is 4 or greater, destroy up to one target nonland permanent.")?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_other_creature_death_or_exile,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_self_power_death_or_exile, module)?)?;
    Ok(())
}
