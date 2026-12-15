use crate::treasure_cast_results::{self as rules, PaidCastResult};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyMapping, PyString, PyTuple};
use std::collections::{BTreeMap, BTreeSet};

#[pyfunction]
fn paid_cast_result_route(body: &str) -> Option<(&'static str, u64)> {
    match rules::paid_cast_result(body)? {
        PaidCastResult::ClassDamage => Some(("class-damage", 0)),
        PaidCastResult::DrawAndLoseLife(amount) => Some(("draw-loss", amount)),
    }
}

#[pyfunction]
fn paid_cast_draw_loss(
    py: Python<'_>,
    amount: u64,
) -> PyResult<(Bound<'_, PyDict>, Bound<'_, PyDict>)> {
    let draw = PyDict::new(py);
    draw.set_item("op", "draw")?;
    draw.set_item("player", "$controller")?;
    draw.set_item("count", 1_i64)?;
    draw.set_item("private", true)?;
    let life = PyDict::new(py);
    life.set_item("op", "lose_life")?;
    life.set_item("player", "$controller")?;
    life.set_item("amount", amount)?;
    Ok((draw, life))
}

#[pyfunction]
fn parsed_class_levels(py: Python<'_>, lines: Vec<String>) -> Option<Vec<(usize, u8, String)>> {
    rules::class_levels(&lines, |text| {
        PyString::new(py, text)
            .call_method0("isdecimal")
            .and_then(|value| value.is_truthy())
            .unwrap_or(false)
    })
    .map(|levels| {
        levels
            .into_iter()
            .map(|row| (row.activation_row, row.level, row.mana.to_uppercase()))
            .collect()
    })
}

#[pyfunction]
fn class_node_is_static(kind: &str, handlers: bool, has_dependencies: bool) -> bool {
    handlers || kind == "keyword_ability" && has_dependencies
}

#[pyfunction]
fn class_keyword_members(
    printed: Vec<(String, String)>,
    mechanics: BTreeSet<String>,
) -> Vec<String> {
    BTreeMap::from_iter(printed)
        .into_iter()
        .filter_map(|(normalized, keyword)| mechanics.contains(&normalized).then_some(keyword))
        .collect()
}

#[pyfunction]
fn paid_cast_mentions_field(value: &Bound<'_, PyAny>, field: &str) -> PyResult<bool> {
    if let Ok(mapping) = value.cast::<PyMapping>() {
        if value.call_method1("get", ("field",))?.eq(field)? {
            return Ok(true);
        }
        for child in mapping.values()?.try_iter()? {
            if paid_cast_mentions_field(&child?, field)? {
                return Ok(true);
            }
        }
    } else if value.is_instance_of::<PyList>() || value.is_instance_of::<PyTuple>() {
        for child in value.try_iter()? {
            if paid_cast_mentions_field(&child?, field)? {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[pyfunction]
fn paid_cast_common_scope(
    program: &Bound<'_, PyAny>,
    subscriptions: bool,
    condition_matches: bool,
    required_coverage: BTreeSet<String>,
) -> PyResult<bool> {
    if subscriptions
        || !condition_matches
        || !program.getattr("event")?.eq("spell.cast")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || !program.getattr("trigger_limit")?.is_none()
    {
        return Ok(false);
    }
    let coverage = program.getattr("coverage")?;
    required_coverage.iter().try_fold(true, |present, marker| {
        Ok(present && coverage.contains(marker)?)
    })
}

#[pyfunction]
fn paid_cast_draw_loss_matches(
    effects: &Bound<'_, PyAny>,
    freeze: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    if effects.len()? != 2 {
        return Ok(false);
    }
    let draw = effects.get_item(0)?;
    let life = effects.get_item(1)?;
    let amount = life.call_method1("get", ("amount",))?;
    let count = draw.call_method1("get", ("count",))?;
    let private = draw.call_method1("get", ("private",))?;
    let Ok(amount) = amount.extract::<u64>() else {
        return Ok(false);
    };
    if amount == 0
        || amount > i64::MAX as u64
        || !count.is_exact_instance_of::<pyo3::types::PyInt>()
        || !private.is_exact_instance_of::<PyBool>()
        || !private.is_truthy()?
        || !life
            .call_method1("get", ("amount",))?
            .is_exact_instance_of::<pyo3::types::PyInt>()
    {
        return Ok(false);
    }
    let (expected_draw, expected_life) = paid_cast_draw_loss(effects.py(), amount)?;
    Ok(freeze.call1((draw,))?.eq(freeze.call1((expected_draw,))?)?
        && freeze.call1((life,))?.eq(freeze.call1((expected_life,))?)?)
}

#[pyfunction]
fn paid_cast_validate_receipt(
    original: &Bound<'_, PyAny>,
    context: &Bound<'_, PyAny>,
    controller: &str,
    allow_copy: bool,
) -> PyResult<Option<bool>> {
    let text = |key| -> PyResult<Option<String>> {
        Ok(context
            .call_method1("get", (key,))?
            .extract::<String>()
            .ok())
    };
    let orig_stack = original.getattr("stack_ref")?.extract::<String>()?;
    let orig_identity = original.getattr("logical_object_id")?.extract::<String>()?;
    let stack = text("stack")?;
    let identity = text("logical_object_id")?;
    if stack.as_deref() != Some(&orig_stack)
        || identity.as_deref() != Some(&orig_identity)
        || !original
            .getattr("mana_value")?
            .eq(context.call_method1("get", ("mana_value",))?)?
    {
        return Ok(None);
    }
    Ok(Some(rules::valid_paid_cast_occurrence(
        &orig_stack,
        stack.as_deref().unwrap_or_default(),
        &orig_identity,
        identity.as_deref().unwrap_or_default(),
        &original.getattr("controller")?.extract::<String>()?,
        controller,
        !original.getattr("treasure_mana_spent")?.is_none(),
        allow_copy && text("copied_from_stack")?.is_some_and(|value| !value.is_empty()),
    )))
}

#[pyfunction]
fn native_class_dice_target_menace_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "Whenever you roll one or more dice, target creature you control ",
            "gets +2/+0 and gains menace until end of turn."
        ))
}

#[pyfunction]
fn native_class_controller_haste_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("Creatures you control have haste.")
}

#[pyfunction]
fn is_class_turn_equipped_creature_keywords_text(text: &str) -> bool {
    text.trim().eq_ignore_ascii_case(
        "During your turn, equipped creatures you control have double strike and haste.",
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_class_turn_equipped_creature_keywords_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_class_dice_target_menace_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_class_controller_haste_text,
        module
    )?)?;
    module.add(
        "PAID_CAST_FIXED_DRAW_LOSS_TEMPLATE",
        rules::FIXED_DRAW_LOSS_TEMPLATE,
    )?;
    module.add_function(wrap_pyfunction!(paid_cast_result_route, module)?)?;
    module.add_function(wrap_pyfunction!(paid_cast_draw_loss, module)?)?;
    module.add_function(wrap_pyfunction!(parsed_class_levels, module)?)?;
    module.add_function(wrap_pyfunction!(class_node_is_static, module)?)?;
    module.add_function(wrap_pyfunction!(class_keyword_members, module)?)?;
    module.add_function(wrap_pyfunction!(paid_cast_mentions_field, module)?)?;
    module.add_function(wrap_pyfunction!(paid_cast_common_scope, module)?)?;
    module.add_function(wrap_pyfunction!(paid_cast_draw_loss_matches, module)?)?;
    module.add_function(wrap_pyfunction!(paid_cast_validate_receipt, module)?)?;
    Ok(())
}
