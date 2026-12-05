use crate::own_turn_life_loss_replacement as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyInt, PyMapping, PyString, PyTuple};
use std::collections::BTreeMap;

fn field<'py>(mapping: &Bound<'py, PyAny>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (name,))
}

fn exact_int(value: &Bound<'_, PyAny>, expected: i64) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyInt>() && value.eq(expected)?)
}

#[pyfunction]
fn own_turn_opponent_life_loss_clause(text: &str) -> bool {
    rules::loss_double_clause(text)
}

#[pyfunction]
fn active_life_loss_multiplier_controller(controller: &str, active: Option<&str>) -> bool {
    rules::applies_during_active_controller(controller, active)
}

#[pyfunction]
fn valid_life_loss_multiplier_descriptor(
    descriptor: &Bound<'_, PyAny>,
    handler: &str,
) -> PyResult<bool> {
    let Ok(mapping) = descriptor.cast::<PyMapping>() else {
        return Ok(false);
    };
    Ok(mapping.len()? == 3
        && field(descriptor, "handler_id")?.eq(handler)?
        && field(descriptor, "event")?.eq("life.change")?
        && exact_int(&field(descriptor, "schema_version")?, 1)?)
}

fn term_value<'py>(
    conditions: &Bound<'py, PyAny>,
    key: &str,
    operator: &str,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let term = field(conditions, key)?;
    let Ok(mapping) = term.cast::<PyMapping>() else {
        return Ok(None);
    };
    if mapping.len()? != 1 || !term.contains(operator)? {
        return Ok(None);
    }
    Ok(Some(term.get_item(operator)?))
}

#[pyfunction]
fn compose_own_turn_payment_loss<'py>(
    effects: &Bound<'py, PyAny>,
    actor: &str,
    amount: &Bound<'py, PyAny>,
    handler_id: &str,
) -> PyResult<(Bound<'py, PyAny>, Vec<(String, String)>)> {
    let invalid =
        || PyValueError::new_err("Life payment requires the registered commuting loss multipliers");
    if !amount.is_exact_instance_of::<PyInt>() || !amount.ge(0)? {
        return Err(invalid());
    }
    if amount.eq(0)? {
        return Ok((amount.clone(), Vec::new()));
    }
    let mut by_id = BTreeMap::new();
    let mut modified = amount.clone();
    let prefix = format!("{handler_id}:");
    for effect in effects.try_iter()? {
        let effect = effect?;
        let identity = effect.getattr("effect_id")?.extract::<String>()?;
        let source = effect.getattr("source_id")?.extract::<String>()?;
        let conditions = effect.getattr("conditions")?;
        if !identity.starts_with(&prefix)
            || source.is_empty()
            || !effect.getattr("event_kind")?.eq("life.change")?
            || effect.getattr("optional")?.is_truthy()?
            || effect.getattr("decline_operations")?.is_truthy()?
            || !effect.getattr("application_group_id")?.is_none()
            || conditions.len()? != 3
        {
            return Err(invalid());
        }
        let Some(direction) = term_value(&conditions, "direction", "eq")? else {
            return Err(invalid());
        };
        let Some(excluded) = term_value(&conditions, "affected_player", "not_in")? else {
            return Err(invalid());
        };
        let Some(nonzero) = term_value(&conditions, "amount", "not_in")? else {
            return Err(invalid());
        };
        if !direction.eq("loss")?
            || !excluded.is_instance_of::<PyTuple>()
            || excluded.len()? != 2
            || !excluded.get_item(0)?.is_exact_instance_of::<PyString>()
            || !excluded.get_item(0)?.is_truthy()?
            || !excluded.get_item(1)?.is_none()
            || !nonzero.is_instance_of::<PyTuple>()
            || nonzero.len()? != 1
            || !exact_int(&nonzero.get_item(0)?, 0)?
        {
            return Err(invalid());
        }
        let operations = effect.getattr("operations")?;
        if operations.len()? != 1 {
            return Err(invalid());
        }
        let operation = operations.get_item(0)?.call_method0("to_dict")?;
        if operation.len()? != 3
            || !field(&operation, "op")?.eq("multiply")?
            || !field(&operation, "field")?.eq("amount")?
            || !exact_int(&field(&operation, "factor")?, 2)?
        {
            return Err(invalid());
        }
        if excluded.get_item(0)?.eq(actor)? {
            continue;
        }
        if by_id.insert(identity, source).is_some() {
            return Err(invalid());
        }
        modified = modified.call_method1("__mul__", (2_i64,))?;
    }
    Ok((modified, by_id.into_iter().collect()))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        own_turn_opponent_life_loss_clause,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        active_life_loss_multiplier_controller,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        valid_life_loss_multiplier_descriptor,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(compose_own_turn_payment_loss, module)?)?;
    Ok(())
}
