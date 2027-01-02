use crate::monarch_upkeep_tokens as rules;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PyMapping, PyString, PyTuple};

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

#[pyfunction]
fn matches_opponent_monarch_upkeep(prefix: &str, condition: &str) -> bool {
    rules::matches_upkeep_condition(prefix, condition)
}

#[pyfunction(signature = (controller, monarch, active))]
fn opposing_active_monarch(controller: &str, monarch: Option<&str>, active: Vec<String>) -> bool {
    rules::opponent_is_monarch(controller, monarch, &active)
}

#[pyfunction]
fn closed_monarch_designation_effect(effect: &Bound<'_, PyAny>) -> PyResult<bool> {
    let Ok(mapping) = effect.cast::<PyMapping>() else {
        return Ok(false);
    };
    Ok(mapping.len()? == 2
        && field(effect, "op")?.eq("become_monarch")?
        && field(effect, "player")?.eq("$controller")?)
}

#[pyfunction]
fn monarch_upkeep_leaf_is_closed(leaf: &Bound<'_, PyAny>, name: &str) -> PyResult<bool> {
    let Ok(mapping) = leaf.cast::<PyMapping>() else {
        return Ok(false);
    };
    let value = field(leaf, "value")?;
    Ok(mapping.len()? == 3
        && field(leaf, "field")?.eq(name)?
        && field(leaf, "op")?.eq("eq")?
        && value.is_exact_instance_of::<PyBool>()
        && value.is_truthy()?)
}

#[pyfunction]
fn contains_monarch_upkeep_leaf(leaf: &Bound<'_, PyAny>, name: &str) -> PyResult<bool> {
    if let Ok(mapping) = leaf.cast::<PyMapping>() {
        if field(leaf, "field")?.eq(name)? {
            return Ok(true);
        }
        for child in mapping.values()?.try_iter()? {
            if contains_monarch_upkeep_leaf(&child?, name)? {
                return Ok(true);
            }
        }
    } else if leaf.is_instance_of::<PyTuple>() || leaf.is_instance_of::<PyList>() {
        for child in leaf.try_iter()? {
            if contains_monarch_upkeep_leaf(&child?, name)? {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[pyfunction]
fn closed_monarch_upkeep_token_program(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq("step.begin")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("trigger_limit")?.is_none()
        && program
            .getattr("coverage")?
            .contains("intervening_condition")?
        && !program.getattr("requires_arbiter")?.is_truthy()?
        && program.getattr("effects")?.len()? == 1)
}

#[pyfunction]
fn single_ordinary_monarch_creature_token(effect: &Bound<'_, PyAny>) -> PyResult<bool> {
    let quantity = field(effect, "quantity")?;
    Ok(quantity.is_exact_instance_of::<PyInt>()
        && quantity.eq(1)?
        && !effect.contains("tapped")?
        && field(&field(effect, "characteristics")?, "type_line")?
            .extract::<String>()?
            .starts_with("Token Creature — "))
}

#[pyfunction]
fn opposing_monarch_upkeep_occurrence(
    context: &Bound<'_, PyAny>,
    controller: &str,
    active: Vec<String>,
) -> PyResult<bool> {
    if !field(context, "event")?.eq("step.begin")? || !field(context, "step")?.eq("upkeep")? {
        return Ok(false);
    }
    let player = field(context, "player")?;
    if !player.is_exact_instance_of::<PyString>() || !active.contains(&player.extract::<String>()?)
    {
        return Ok(false);
    }
    let copy = field(context, "copied_from_stack")?;
    let copied = copy.is_exact_instance_of::<PyString>() && copy.is_truthy()?;
    Ok((!context.contains("copied_from_stack")? || copied) && (player.eq(controller)? || copied))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_opponent_monarch_upkeep, module)?)?;
    module.add_function(wrap_pyfunction!(opposing_active_monarch, module)?)?;
    module.add_function(wrap_pyfunction!(closed_monarch_designation_effect, module)?)?;
    module.add_function(wrap_pyfunction!(monarch_upkeep_leaf_is_closed, module)?)?;
    module.add_function(wrap_pyfunction!(contains_monarch_upkeep_leaf, module)?)?;
    module.add_function(wrap_pyfunction!(
        closed_monarch_upkeep_token_program,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        single_ordinary_monarch_creature_token,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        opposing_monarch_upkeep_occurrence,
        module
    )?)?;
    Ok(())
}
