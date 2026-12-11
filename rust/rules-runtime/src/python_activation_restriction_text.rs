use crate::activation_restriction_text as rules;
use pyo3::prelude::*;

#[pyfunction]
fn compiled_activation_restriction_suffix(normalized: &str) -> Option<(&'static str, String)> {
    rules::attached_restriction(normalized).map(|(kind, condition)| (kind, condition.to_owned()))
}

#[pyfunction]
fn compiled_activation_restriction_prefix(text: &str) -> Option<String> {
    rules::restriction_prefix(text).map(str::to_owned)
}

#[pyfunction(signature = (actual, printed, timing, conditions))]
fn activation_restriction_fully_represented(
    actual: Option<&str>,
    printed: Option<&str>,
    timing: bool,
    conditions: bool,
) -> bool {
    rules::complete_representation(actual, printed, timing, conditions)
}

#[pyfunction]
fn source_sacrifice_damage_and_removal_text(text: &str) -> Option<String> {
    rules::sacrifice_damage_material(text).map(str::to_owned)
}

#[pyfunction]
fn compound_activation_parts(text: &str) -> Option<Vec<String>> {
    let parts = text.split(" and only ").collect::<Vec<_>>();
    ((2..=4).contains(&parts.len()) && !parts.contains(&""))
        .then(|| parts.into_iter().map(str::to_owned).collect())
}

#[pyfunction]
fn read_compound_activation<'py>(
    specs: &Bound<'py, PyAny>,
) -> PyResult<Option<(bool, Py<PyAny>, Vec<Bound<'py, PyAny>>)>> {
    let mut limit = specs.py().None();
    let mut sorcery_speed = false;
    let mut conditions: Vec<Bound<'py, PyAny>> = Vec::new();
    for spec in specs.try_iter()? {
        let spec = spec?;
        if spec.is_none() {
            return Ok(None);
        }
        let next_limit = spec.getattr("activation_limit")?;
        if !next_limit.is_none() {
            if !limit.bind(specs.py()).is_none() {
                return Ok(None);
            }
            limit = next_limit.unbind();
        }
        if spec.getattr("sorcery_speed")?.is_truthy()? {
            if sorcery_speed {
                return Ok(None);
            }
            sorcery_speed = true;
        }
        for condition in spec.getattr("conditions")?.try_iter()? {
            let condition = condition?;
            for previous in &conditions {
                if previous.eq(&condition)? {
                    return Ok(None);
                }
            }
            conditions.push(condition);
        }
    }
    Ok(Some((sorcery_speed, limit, conditions)))
}

#[pyfunction]
fn native_controls_attacking_modified_creature(text: &str) -> bool {
    text.eq_ignore_ascii_case("you control an attacking modified creature")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_controls_attacking_modified_creature,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        compiled_activation_restriction_suffix,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        compiled_activation_restriction_prefix,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        activation_restriction_fully_represented,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_sacrifice_damage_and_removal_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(compound_activation_parts, module)?)?;
    module.add_function(wrap_pyfunction!(read_compound_activation, module)?)?;
    Ok(())
}
