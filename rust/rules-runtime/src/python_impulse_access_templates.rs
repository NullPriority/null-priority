use crate::impulse_access_templates as grammar;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString, PyTuple};

#[pyfunction]
pub fn graveyard_price_impulse(normalized: &str) -> Option<(u8, &'static str)> {
    grammar::graveyard_price_impulse(normalized)
}

#[pyfunction]
pub fn parse_impulse_access_template<'py>(
    normalized: &str,
    fixed_number: &Bound<'py, PyAny>,
) -> PyResult<Option<(Bound<'py, PyAny>, &'static str, bool)>> {
    let py = fixed_number.py();
    let template = grammar::parse(
        normalized,
        1_i32.into_pyobject(py)?.into_any(),
        3_i32.into_pyobject(py)?.into_any(),
        |word| {
            let value = PyString::new(py, word);
            if grammar::quantity_is_word(word) || value.call_method0("isdecimal")?.is_truthy()? {
                fixed_number.call1((value,)).map(Some)
            } else {
                Ok(None)
            }
        },
        |count| count.eq(1).unwrap_or(false),
        |count| count.ge(2).unwrap_or(false),
    )?;
    Ok(template.map(|result| (result.count, result.duration, result.spawn_settlement)))
}

#[pyfunction]
pub fn impulse_access_template_id(duration: &str, spawn_settlement: bool) -> &'static str {
    grammar::template_id(duration, spawn_settlement)
}

#[pyfunction]
pub fn compile_impulse_access_template<'py>(
    count: &Bound<'py, PyAny>,
    duration: &str,
    spawn_settlement: bool,
    spawn_effect: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = count.py();
    let effect = if spawn_settlement {
        spawn_effect.call0()?
    } else {
        let fields = PyDict::new(py);
        fields.set_item("op", "fixed_impulse_access")?;
        fields.set_item("player", "$controller")?;
        fields.set_item("count", count)?;
        fields.set_item("duration", duration)?;
        fields.into_any()
    };
    let effects = PyTuple::new(py, [effect])?;
    let mechanics = PyTuple::new(py, [grammar::MECHANIC])?;
    Ok((
        grammar::template_id(duration, spawn_settlement),
        effects,
        py.None(),
        mechanics,
    )
        .into_pyobject(py)?)
}

#[pyfunction]
pub fn is_upkeep_exile_type_tokens(event: &str, variant: &str, normalized: &str) -> bool {
    grammar::upkeep_exile_type_tokens(event, variant, normalized)
}

#[pyfunction]
pub fn native_opponent_top_three_next_turn_text(normalized: &str) -> bool {
    grammar::opponent_top_three_next_turn(normalized)
}

#[pyfunction]
pub fn is_shuffled_top_free_play(ability: &Bound<'_, PyAny>, normalized: &str) -> PyResult<bool> {
    if !grammar::shuffled_top_free_play(normalized) {
        return Ok(false);
    }
    let py = ability.py();
    Ok(ability
        .getattr("zones")?
        .eq(PyTuple::new(py, ["battlefield"])?)?
        && !ability.getattr("mana_ability")?.is_truthy()?
        && !ability.getattr("sorcery_speed")?.is_truthy()?
        && !ability.getattr("activation_conditions")?.is_truthy()?)
}

#[pyfunction]
pub fn impulse_activation_gate_dependency_scope<'py>(
    scope: &Bound<'py, PyDict>,
    mechanic: &str,
    resolve: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let mechanics = scope.as_any().get_item("mechanics")?;
    if !mechanics.contains(mechanic)? {
        return Ok(None);
    }
    let scope = scope.as_any();
    resolve
        .call1((
            scope.get_item("effects")?,
            scope.get_item("target_schema")?,
            scope.get_item("active_zone")?,
            scope.get_item("cost_schema")?,
        ))
        .map(Some)
}
