//! Ordered counter, attack-history reward, and source transformation.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

const THRESHOLD: &str = "end_step_reward_counter_threshold";

#[pyfunction]
fn is_end_step_counter_reward(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Put an invitation counter on this enchantment. ",
        "If you attacked with two or more creatures this turn, draw a card. ",
        "Otherwise, create a 1/1 white Human creature token. ",
        "Then if this enchantment has three or more invitation counters on it, transform it."
    ))
}

#[pyfunction]
fn end_step_counter_reward_effects(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
    let prefix = PyDict::new(py);
    prefix.set_item("op", "place_counters")?;
    prefix.set_item("card", "$source.zone_object")?;
    prefix.set_item("counter", "invitation")?;
    prefix.set_item("amount", 1)?;
    prefix.set_item("source", "$source")?;

    let condition = py.import("quorune.continuous_conditions")?;
    let keywords = PyDict::new(py);
    keywords.set_item("amount", 2)?;
    keywords.set_item("schema_version", 4)?;
    keywords.set_item(
        "fact",
        condition
            .getattr("FixedPublicStateFact")?
            .getattr("CONTROLLER_DISTINCT_CREATURES_ATTACKED_THIS_TURN")?,
    )?;
    let spec = condition.getattr("FixedPublicStateConditionSpec")?.call(
        (condition
            .getattr("FixedPublicStateConditionKind")?
            .getattr("PUBLIC_FACT_AT_LEAST")?,),
        Some(&keywords),
    )?;
    let draw = PyDict::new(py);
    draw.set_item("op", "draw")?;
    draw.set_item("player", "$controller")?;
    draw.set_item("count", 1)?;
    draw.set_item("private", true)?;
    let token = py
        .import("quorune.compiler.token_templates")?
        .getattr("fixed_token_creation_effect_template")?
        .call1(("Create a 1/1 white Human creature token.",))?
        .call_method0("compiled")?;

    let branch = PyDict::new(py);
    branch.set_item("op", "apply_if_public_condition")?;
    branch.set_item("schema_version", 13)?;
    branch.set_item("player", "$controller")?;
    branch.set_item("condition", spec.call_method0("to_dict")?)?;
    branch.set_item("effects", PyList::new(py, [draw])?)?;
    branch.set_item("mechanic_ids", PyList::new(py, ["cr-121-drawing-a-card"])?)?;
    branch.set_item("prefix_mechanic_ids", PyList::new(py, ["cr-122-counters"])?)?;
    branch.set_item(
        "otherwise_effects",
        PyList::new(
            py,
            token
                .get_item(1)?
                .try_iter()?
                .collect::<PyResult<Vec<_>>>()?,
        )?,
    )?;
    branch.set_item(
        "otherwise_mechanic_ids",
        PyList::new(
            py,
            token
                .get_item(3)?
                .try_iter()?
                .collect::<PyResult<Vec<_>>>()?,
        )?,
    )?;

    let transform = PyDict::new(py);
    transform.set_item("op", "transform")?;
    transform.set_item("card", "$source.zone_object")?;
    transform.set_item("expected_transform_count", "$source.transform_count")?;
    transform.set_item(THRESHOLD, 1)?;
    PyTuple::new(py, [prefix, branch, transform])
}

#[pyfunction]
fn end_step_reward_threshold_holds(
    card: &Bound<'_, PyAny>,
    version: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    if !version.is_exact_instance_of::<pyo3::types::PyInt>() || !version.eq(1)? {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Invalid counter threshold descriptor",
        ));
    }
    card.getattr("counters")?
        .call_method1("get", ("invitation", 0))?
        .ge(3)
}

#[pyfunction]
fn is_end_step_draw_then_opponent_hand_damage_text(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case(concat!(
        "At the beginning of each player's end step, that player draws a card. ",
        "If the player is your opponent and has four or more cards in hand, ",
        "this enchantment deals 2 damage to that player."
    ))
}

#[pyfunction]
fn end_step_draw_opponent_hand_damage_applies(
    controller: &str,
    player: &str,
    hand_count: usize,
) -> bool {
    controller != player && hand_count >= 4
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_end_step_draw_then_opponent_hand_damage_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        end_step_draw_opponent_hand_damage_applies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(is_end_step_counter_reward, module)?)?;
    module.add_function(wrap_pyfunction!(end_step_counter_reward_effects, module)?)?;
    module.add_function(wrap_pyfunction!(end_step_reward_threshold_holds, module)?)?;
    Ok(())
}
