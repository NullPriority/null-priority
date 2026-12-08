use crate::legendary_play_draw_life as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PyMapping, PyString, PyTuple};
use std::collections::BTreeSet;

fn field<'py>(value: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    value.call_method1("get", (key,))
}

#[pyfunction]
fn parse_legendary_play_draw_life(text: &str) -> Option<i64> {
    rules::fixed_legendary_play_loss(text)
}

#[pyfunction]
fn committed_legendary_land_type(types: BTreeSet<String>, supertypes: BTreeSet<String>) -> bool {
    rules::played_legendary_land(
        &types.into_iter().collect::<Vec<_>>(),
        &supertypes.into_iter().collect::<Vec<_>>(),
    )
}

#[pyfunction]
fn legendary_land_ref<'py>(
    condition: &Bound<'py, PyAny>,
    ctx: &Bound<'py, PyAny>,
    kind: &str,
    ref_field: &str,
    actor: &str,
) -> PyResult<Option<String>> {
    let Ok(mapping) = condition.cast::<PyMapping>() else {
        return Ok(None);
    };
    let value = field(condition, "value")?;
    if mapping.len()? != 3
        || !field(condition, "field")?.eq(kind)?
        || !field(condition, "op")?.eq("eq")?
        || !value.is_exact_instance_of::<PyBool>()
        || !value.is_truthy()?
        || !field(ctx, "player")?.eq(actor)?
    {
        return Ok(None);
    }
    let reference = field(ctx, ref_field)?;
    if !reference.is_exact_instance_of::<PyString>() {
        return Ok(None);
    }
    let reference = reference.extract::<String>()?;
    Ok((!reference.is_empty() && !reference.starts_with('$')).then_some(reference))
}

#[pyfunction]
fn legendary_play_mentions_leaf(leaf: &Bound<'_, PyAny>, wanted: &str) -> PyResult<bool> {
    if let Ok(mapping) = leaf.cast::<PyMapping>() {
        if field(leaf, "field")?.eq(wanted)? {
            return Ok(true);
        }
        for child in mapping.values()?.try_iter()? {
            if legendary_play_mentions_leaf(&child?, wanted)? {
                return Ok(true);
            }
        }
    } else if leaf.is_instance_of::<PyTuple>() || leaf.is_instance_of::<PyList>() {
        for child in leaf.try_iter()? {
            if legendary_play_mentions_leaf(&child?, wanted)? {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

fn keys<'a>(row: &Bound<'_, PyAny>, expected: &'a [&'a str]) -> PyResult<bool> {
    let Ok(mapping) = row.cast::<PyMapping>() else {
        return Ok(false);
    };
    let actual = mapping
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect::<BTreeSet<_>>();
    Ok(actual == expected.iter().copied().map(str::to_owned).collect())
}

#[pyfunction]
fn closed_legendary_play_draw_life(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    let effects = program.getattr("effects")?;
    let coverage = program.getattr("coverage")?;
    if !program.getattr("event")?.eq("land.played")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || !program.getattr("trigger_limit")?.is_none()
        || program.getattr("requires_arbiter")?.is_truthy()?
        || coverage.contains("intervening_condition")?
        || coverage.contains("one_or_more_event_batch")?
        || effects.len()? != 2
    {
        return Ok(false);
    }
    let draw = effects.get_item(0)?;
    let life = effects.get_item(1)?;
    if !keys(&draw, &["op", "player", "count", "private"])?
        || !keys(&life, &["op", "player", "amount"])?
    {
        return Ok(false);
    }
    let count = field(&draw, "count")?;
    let private = field(&draw, "private")?;
    let amount = field(&life, "amount")?;
    Ok(field(&draw, "op")?.eq("draw")?
        && field(&draw, "player")?.eq("$controller")?
        && count.is_exact_instance_of::<PyInt>()
        && count.eq(1)?
        && private.is_exact_instance_of::<PyBool>()
        && private.is_truthy()?
        && field(&life, "op")?.eq("lose_life")?
        && field(&life, "player")?.eq("$controller")?
        && amount.is_exact_instance_of::<PyInt>()
        && amount.gt(0)?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(parse_legendary_play_draw_life, module)?)?;
    module.add_function(wrap_pyfunction!(committed_legendary_land_type, module)?)?;
    module.add_function(wrap_pyfunction!(legendary_land_ref, module)?)?;
    module.add_function(wrap_pyfunction!(legendary_play_mentions_leaf, module)?)?;
    module.add_function(wrap_pyfunction!(closed_legendary_play_draw_life, module)?)?;
    Ok(())
}
