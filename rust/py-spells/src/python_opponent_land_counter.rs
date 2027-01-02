//! Source counter after a sealed opponent land-entry life-loss result.

use np_python_bridge::python_scalar_bridge::{Value, exact_int, fields, get, map};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyModule};

const EVENT: &str = "land.enter";
const VARIANT: &str = "opponent_land";
const BODY: &str = "that player loses 1 life. put a +1/+1 counter on this creature.";

fn scope(event: &str, active_zone: &str, condition: &Value<'_>) -> PyResult<bool> {
    Ok(event == EVENT
        && active_zone == "battlefield"
        && map(condition)?
        && condition.len()? == 3
        && get(condition, "field")?.eq("controller")?
        && get(condition, "op")?.eq("ne")?
        && get(condition, "value")?.eq("$source.controller")?)
}

fn instructions(py: Python<'_>) -> PyResult<(Bound<'_, PyDict>, Bound<'_, PyDict>)> {
    let loss = fields!(py, "op" => "lose_life", "player" => "$context.controller", "amount" => 1);
    let counter = fields!(py, "op" => "place_counters", "card" => "$source.zone_object",
        "counter" => "+1/+1", "amount" => 1, "source" => "$source");
    Ok((loss, counter))
}

#[pyfunction]
fn native_opponent_land_counter_effects<'py>(
    event: &str,
    active_zone: &str,
    variant: &str,
    condition: &Value<'py>,
    body: &str,
) -> PyResult<Option<(Value<'py>, Value<'py>)>> {
    if variant != VARIANT
        || !body.trim().eq_ignore_ascii_case(BODY)
        || !scope(event, active_zone, condition)?
    {
        return Ok(None);
    }
    let (loss, counter) = instructions(condition.py())?;
    Ok(Some((loss.into_any(), counter.into_any())))
}

#[pyfunction]
fn native_has_opponent_land_counter_effects(effects: &Value<'_>) -> PyResult<bool> {
    if effects.len()? != 2 {
        return Ok(false);
    }
    let loss = effects.get_item(0)?;
    let counter = effects.get_item(1)?;
    let (expected_loss, expected_counter) = instructions(effects.py())?;
    Ok(map(&loss)?
        && map(&counter)?
        && exact_int(&get(&loss, "amount")?, 1)?
        && exact_int(&get(&counter, "amount")?, 1)?
        && loss.eq(expected_loss)?
        && counter.eq(expected_counter)?)
}

#[pyfunction]
fn native_opponent_land_counter_scope(
    event: &str,
    active_zone: &str,
    condition: &Value<'_>,
) -> PyResult<bool> {
    scope(event, active_zone, condition)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_opponent_land_counter_effects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_has_opponent_land_counter_effects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_land_counter_scope,
        module
    )?)?;
    Ok(())
}
