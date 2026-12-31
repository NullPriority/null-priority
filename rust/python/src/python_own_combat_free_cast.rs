use crate::own_combat_free_cast as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyString};

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

#[pyfunction]
fn own_combat_free_cast_result(text: &str) -> bool {
    rules::matches_result(text)
}

#[pyfunction]
fn own_combat_free_cast_version(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyInt>() && value.eq(rules::VERSION)?)
}

#[pyfunction]
fn own_combat_free_cast_program(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq("damage.dealt.self")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("effects")?.len()? == 1
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && program.getattr("trigger_limit")?.is_none()
        && !program.getattr("requires_arbiter")?.is_truthy()?)
}

#[pyfunction]
fn own_combat_free_cast_item(
    item: &Bound<'_, PyAny>,
    players: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let facts = item.getattr("context")?;
    let amount = field(&facts, "amount")?;
    let target = field(&facts, "target")?;
    let combat = field(&facts, "combat")?;
    let source = field(&facts, "source_object_id")?;
    let incarnation = field(&facts, "source_logical_object_id")?;
    let kind = item.getattr("kind")?;
    let copied_from = field(&facts, "copied_from_stack")?;
    let copied = kind.eq("triggered_ability_copy")?
        && copied_from.is_exact_instance_of::<PyString>()
        && copied_from.is_truthy()?;
    Ok((kind.eq("triggered_ability")? || copied)
        && !item.getattr("targets")?.is_truthy()?
        && field(&facts, "event")?.eq("damage.dealt")?
        && combat.is_exact_instance_of::<PyBool>()
        && combat.is_truthy()?
        && amount.is_exact_instance_of::<PyInt>()
        && amount.gt(0)?
        && field(&facts, "target_kind")?.eq("player")?
        && target.is_exact_instance_of::<PyString>()
        && players.contains(target)?
        && source.is_exact_instance_of::<PyString>()
        && source.is_truthy()?
        && source.eq(item.getattr("source_object_id")?)?
        && (copied || field(&facts, "source_controller")?.eq(item.getattr("controller")?)?)
        && incarnation.is_exact_instance_of::<PyString>()
        && incarnation.is_truthy()?
        && field(&facts, "source_identity_key")?
            .eq(format!("{}|battlefield", incarnation.extract::<String>()?))?)
}

#[pyfunction]
fn combat_commander_result(text: &str) -> bool {
    rules::commander_result(text)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(combat_commander_result, module)?)?;
    module.add_function(wrap_pyfunction!(own_combat_free_cast_result, module)?)?;
    module.add_function(wrap_pyfunction!(own_combat_free_cast_version, module)?)?;
    module.add_function(wrap_pyfunction!(own_combat_free_cast_program, module)?)?;
    module.add_function(wrap_pyfunction!(own_combat_free_cast_item, module)?)?;
    Ok(())
}
