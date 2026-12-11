use crate::command_storm_grant as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyMapping};

fn field<'py>(data: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    data.call_method1("get", (key,))
}

#[pyfunction]
fn parse_command_storm_grant(text: &str) -> bool {
    rules::command_storm_clause(text)
}

#[pyfunction]
fn fixed_riot_grant_scope(normalized: &str) -> Option<&'static str> {
    match normalized {
        "nontoken creatures you control have riot" => Some("nontoken"),
        "other spiders you control have riot" => Some("other-spider"),
        _ => None,
    }
}

#[pyfunction]
fn qualifies_for_command_storm(types: Vec<String>) -> bool {
    rules::supported_spell_type(&types)
}

#[pyfunction]
fn valid_command_storm_handler(descriptor: &Bound<'_, PyAny>, handler: &str) -> PyResult<bool> {
    let Ok(mapping) = descriptor.cast::<PyMapping>() else {
        return Ok(false);
    };
    let version = field(descriptor, "schema_version")?;
    Ok(mapping.len()? == 3
        && field(descriptor, "handler_id")?.eq(handler)?
        && field(descriptor, "event")?.eq("characteristics.evaluate")?
        && version.is_exact_instance_of::<PyInt>()
        && version.eq(1)?)
}

#[pyfunction]
fn valid_command_storm_program(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    let provenance = program.getattr("provenance")?;
    let child = field(&provenance, "granted_only")?;
    Ok(program.getattr("active_zone")?.eq("command")?
        && program.getattr("event")?.eq("characteristics.evaluate")?
        && program.getattr("effects")?.len()? == 0
        && program.getattr("handlers")?.len()? == 1
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && program.getattr("event_condition")?.is_none()
        && !program.getattr("requires_arbiter")?.is_truthy()?
        && child.is_exact_instance_of::<PyBool>()
        && child.is_truthy()?)
}

#[pyfunction]
fn fixed_controller_draw_before_emblem(effect: &Bound<'_, PyAny>) -> PyResult<bool> {
    let Ok(mapping) = effect.cast::<PyMapping>() else {
        return Ok(false);
    };
    let count = field(effect, "count")?;
    let private = field(effect, "private")?;
    Ok(mapping.len()? == 4
        && field(effect, "op")?.eq("draw")?
        && field(effect, "player")?.eq("$controller")?
        && private.is_exact_instance_of::<PyBool>()
        && private.is_truthy()?
        && count.is_exact_instance_of::<PyInt>()
        && count.gt(0)?)
}

#[pyfunction]
fn closed_draw_then_emblem_activation(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    let cost = program.getattr("cost_schema")?;
    if cost.cast::<PyMapping>().is_err() {
        return Ok(false);
    }
    let delta = field(&cost, "loyalty_delta")?;
    Ok(program.getattr("event")?.eq("activate")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("target_schema")?.is_none()
        && program.getattr("event_condition")?.is_none()
        && program.getattr("handlers")?.len()? == 1
        && program.getattr("effects")?.len()? == 2
        && delta.is_exact_instance_of::<PyInt>()
        && delta.lt(0)?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(parse_command_storm_grant, module)?)?;
    module.add_function(wrap_pyfunction!(fixed_riot_grant_scope, module)?)?;
    module.add_function(wrap_pyfunction!(qualifies_for_command_storm, module)?)?;
    module.add_function(wrap_pyfunction!(valid_command_storm_handler, module)?)?;
    module.add_function(wrap_pyfunction!(valid_command_storm_program, module)?)?;
    module.add_function(wrap_pyfunction!(
        fixed_controller_draw_before_emblem,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        closed_draw_then_emblem_activation,
        module
    )?)?;
    Ok(())
}
