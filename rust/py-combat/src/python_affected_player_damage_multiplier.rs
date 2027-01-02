use crate::affected_player_damage_multiplier as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyMapping, PyString};
use std::collections::BTreeSet;

fn field<'py>(map: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    map.call_method1("get", (key,))
}

fn text(value: &Bound<'_, PyAny>) -> Option<String> {
    value
        .is_exact_instance_of::<PyString>()
        .then(|| value.extract::<String>().ok())
        .flatten()
}

fn exact_bool(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyBool>() && value.is_truthy()?)
}

#[pyfunction]
fn source_damage_multiplier_subject(text: &str) -> Option<String> {
    rules::source_damage_multiplier_subject(text).map(str::to_owned)
}

#[pyfunction]
fn damage_multiplier_recipient_is_closed(
    effect: &Bound<'_, PyAny>,
    op: &str,
    resolved: bool,
) -> PyResult<bool> {
    let Ok(map) = effect.cast::<PyMapping>() else {
        return Ok(false);
    };
    let version = field(effect, "schema_version")?;
    let recipient = text(&field(effect, "recipient_player")?).unwrap_or_default();
    Ok(map.len()? == 3
        && field(effect, "op")?.eq(op)?
        && version.is_exact_instance_of::<PyInt>()
        && version.eq(3)?
        && (if resolved {
            !recipient.is_empty() && !recipient.starts_with('$')
        } else {
            recipient == "$context.target"
        }))
}

#[pyfunction]
fn damage_multiplier_combat_source_scope(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq("damage.dealt.self")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("trigger_limit")?.is_none()
        && !program.getattr("requires_arbiter")?.is_truthy()?
        && program.getattr("effects")?.len()? == 1)
}

#[pyfunction]
fn original_player_damage_multiplier_occurrence(
    item: &Bound<'_, PyAny>,
    actor: &str,
    recipient: &str,
) -> PyResult<bool> {
    if !item.getattr("kind")?.eq("triggered_ability")?
        || item.getattr("targets")?.is_truthy()?
        || !item.getattr("controller")?.eq(actor)?
    {
        return Ok(false);
    }
    let context = item.getattr("context")?;
    let from_copy =
        text(&field(&context, "copied_from_stack")?).is_some_and(|value| !value.is_empty());
    if context.contains("copied_from_stack")? && !from_copy {
        return Ok(false);
    }
    let source = item.getattr("source_object_id")?;
    let damage = field(&context, "amount")?;
    Ok(exact_bool(&field(&context, "currently_resolving")?)?
        && field(&context, "event")?.eq("damage.dealt")?
        && exact_bool(&field(&context, "combat")?)?
        && field(&context, "target_kind")?.eq("player")?
        && field(&context, "target")?.eq(recipient)?
        && field(&context, "target_controller")?.eq(recipient)?
        && text(&source).is_some_and(|value| !value.is_empty())
        && field(&context, "source_object_id")?.eq(source)?
        && (from_copy || field(&context, "source_controller")?.eq(actor)?)
        && damage.is_exact_instance_of::<PyInt>()
        && damage.gt(0)?)
}

#[pyfunction]
fn closed_damage_multiplier_recipient_wire(value: &Bound<'_, PyAny>, kind: &str) -> PyResult<bool> {
    let Ok(map) = value.cast::<PyMapping>() else {
        return Ok(false);
    };
    let names = map
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect::<BTreeSet<_>>();
    let expected = [
        "effect_kind",
        "schema_version",
        "effect_id",
        "source_id",
        "timestamp",
        "duration",
        "expires_on_next_turn_of",
        "recipient_player",
    ]
    .into_iter()
    .map(str::to_owned)
    .collect::<BTreeSet<_>>();
    let version = field(value, "schema_version")?;
    Ok(names == expected
        && field(value, "effect_kind")?.eq(kind)?
        && version.is_exact_instance_of::<PyInt>()
        && version.eq(3)?
        && field(value, "duration")?.eq("until_next_turn")?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(source_damage_multiplier_subject, module)?)?;
    module.add_function(wrap_pyfunction!(
        damage_multiplier_recipient_is_closed,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        damage_multiplier_combat_source_scope,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        original_player_damage_multiplier_occurrence,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        closed_damage_multiplier_recipient_wire,
        module
    )?)?;
    Ok(())
}
