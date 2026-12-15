//! The authoritative current-turn combat ordinal and one sealed Equipment result.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList};

type Object<'py> = Bound<'py, PyAny>;
const FIELD: &str = "first_combat_phase_this_turn";
const SCOPE: &str = "first_combat_equipped_attacker";
const FOLLOWUP: &str = "extra_combat_after_untap";
const VERSION: i64 = 8;
const ALL_ATTACKERS_BODY: &str = concat!(
    "if it's the first combat phase of the turn, untap each attacking creature. ",
    "after this phase, there is an additional combat phase."
);
const BODY: &str = "if it's the first combat phase of the turn, untap it. after this phase, there is an additional combat phase.";

fn integer(value: &Object<'_>, expected: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(expected)
}

#[pyfunction]
fn native_validate_combat_phase_count(version: &Object<'_>, count: &Object<'_>) -> PyResult<()> {
    if !integer(version, 1) || !count.is_exact_instance_of::<PyInt>() || count.lt(0)? {
        return Err(PyValueError::new_err(
            "Combat phase history requires its exact version and nonnegative ordinal",
        ));
    }
    Ok(())
}

#[pyfunction]
fn native_next_combat_phase_count<'py>(
    version: &Object<'py>,
    count: &Object<'py>,
) -> PyResult<Object<'py>> {
    native_validate_combat_phase_count(version, count)?;
    count.call_method1("__add__", (1i64,))
}

#[pyfunction]
fn native_first_combat_phase(
    version: &Object<'_>,
    count: &Object<'_>,
    current: i64,
    historical: i64,
    phase: &str,
) -> PyResult<bool> {
    if version.is_none() && count.is_none() {
        return Ok(false);
    }
    native_validate_combat_phase_count(version, count)?;
    Ok(current == historical && phase == "combat" && integer(count, 1))
}

fn matches_equipped_combat_body(body: &str, expected: &str) -> bool {
    body.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('’', "'")
        .eq_ignore_ascii_case(expected)
}

#[pyfunction]
fn native_equipped_combat_phase_text(body: &str) -> bool {
    matches_equipped_combat_body(body, BODY)
}

#[pyfunction]
fn native_equipped_first_combat_all_attackers_text(body: &str) -> bool {
    matches_equipped_combat_body(body, ALL_ATTACKERS_BODY)
}

fn leaf<'py>(
    py: Python<'py>,
    field: &str,
    op: &str,
    value: impl IntoPyObject<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    result.set_item("field", field)?;
    result.set_item("op", op)?;
    result.set_item("value", value)?;
    Ok(result)
}

#[pyfunction]
fn native_first_combat_phase_leaf(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    leaf(py, FIELD, "truthy", true)
}

#[pyfunction]
fn native_first_equipped_combat_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let shape = PyDict::new(py);
    shape.set_item(
        "all",
        PyList::new(
            py,
            [
                leaf(py, "source_attachment_target_ref", "eq", "$context.card")?,
                native_first_combat_phase_leaf(py)?,
            ],
        )?,
    )?;
    Ok(shape)
}

#[pyfunction]
fn native_first_equipped_combat_condition_closed(
    condition: &Object<'_>,
    leaf: bool,
) -> PyResult<bool> {
    let py = condition.py();
    let expected = if leaf {
        native_first_combat_phase_leaf(py)?
    } else {
        native_first_equipped_combat_condition(py)?
    };
    if !condition.eq(expected)? {
        return Ok(false);
    }
    let field = if leaf {
        condition.clone()
    } else {
        condition.get_item("all")?.get_item(1)?
    };
    Ok(field.get_item("value")?.is_exact_instance_of::<PyBool>())
}

#[pyfunction]
fn native_first_equipped_combat_effect(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let attachment = PyDict::new(py);
    attachment.set_item("kind", "source_attachment")?;
    attachment.set_item("relation", "equipped_object")?;
    attachment.set_item("required_card_type", "creature")?;
    attachment.set_item("schema_version", 1)?;
    let followup = PyDict::new(py);
    followup.set_item("schema_version", VERSION)?;
    followup.set_item(SCOPE, attachment)?;
    let effect = PyDict::new(py);
    effect.set_item("op", "untap")?;
    effect.set_item(FOLLOWUP, followup)?;
    Ok(effect)
}

#[pyfunction]
fn native_first_equipped_combat_effect_closed(effect: &Object<'_>) -> PyResult<bool> {
    let payload = effect.call_method1("get", (FOLLOWUP,))?;
    if payload.is_none() {
        return Ok(false);
    }
    Ok(
        integer(&payload.call_method1("get", ("schema_version",))?, VERSION)
            && effect.eq(native_first_equipped_combat_effect(effect.py())?)?,
    )
}

#[pyfunction]
fn native_first_equipped_combat_attacker<'py>(
    transition: &Object<'py>,
    attachment: &Object<'py>,
    item: &Object<'py>,
) -> PyResult<Object<'py>> {
    let invalid = || {
        PyValueError::new_err(
            "The first-combat result needs the original Equipment and declared attacker",
        )
    };
    let context = item.getattr("context")?;
    let saved_equipment = attachment.getattr("source")?;
    let creature = attachment.getattr("attached_object")?;
    let get = |key| context.call_method1("get", (key,));
    if creature.is_none()
        || !attachment
            .getattr("relation")?
            .getattr("value")?
            .eq("equipped_object")?
        || !saved_equipment
            .getattr("object_id")?
            .eq(item.getattr("source_object_id")?)?
        || !saved_equipment
            .getattr("logical_object_id")?
            .eq(get("source_logical_object_id")?)?
        || !creature.getattr("reference")?.eq(get("card")?)?
        || !transition.getattr("transition_id")?.eq(get("event_id")?)?
    {
        return Err(invalid());
    }
    let id = creature.getattr("object_id")?;
    let logical = creature.getattr("logical_object_id")?;
    let controller = get("controller")?;
    let mut participant = false;
    let mut assignment = false;
    for row in transition.getattr("participants")?.try_iter()? {
        let row = row?;
        if row.getattr("object_id")?.eq(&id)?
            && row.getattr("logical_object_id")?.eq(&logical)?
            && row.getattr("controller")?.eq(&controller)?
        {
            participant = true;
            break;
        }
    }
    for row in transition.getattr("assignments")?.try_iter()? {
        if row?.getattr("attacker_object_id")?.eq(&id)? {
            assignment = true;
            break;
        }
    }
    if !participant || !assignment {
        return Err(invalid());
    }
    Ok(creature)
}

#[pyfunction]
fn native_equipped_creature_phase_out_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("equipped creature phases out.")
}

#[pyfunction]
fn is_second_cast_prowess_attachment_text(text: &str) -> bool {
    let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
    normalized.strip_prefix("Flurry — ").unwrap_or(&normalized).eq_ignore_ascii_case(concat!(
        "Whenever you cast your second spell each turn, create a 1/1 white Monk creature token ",
        "with prowess. You may attach this Equipment to it."
    ))
}

#[pyfunction]
fn native_modified_attack_extra_combat_text(body: &str) -> bool {
    body.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "untap all modified creatures you control. ",
            "after this phase, there is an additional combat phase."
        ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_modified_attack_extra_combat_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        is_second_cast_prowess_attachment_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_creature_phase_out_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_combat_phase_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_next_combat_phase_count, module)?)?;
    module.add_function(wrap_pyfunction!(native_first_combat_phase, module)?)?;
    module.add_function(wrap_pyfunction!(native_equipped_combat_phase_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_first_combat_all_attackers_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_first_combat_phase_leaf, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_first_equipped_combat_condition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_first_equipped_combat_condition_closed,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_first_equipped_combat_effect,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_first_equipped_combat_effect_closed,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_first_equipped_combat_attacker,
        module
    )?)?;
    Ok(())
}
