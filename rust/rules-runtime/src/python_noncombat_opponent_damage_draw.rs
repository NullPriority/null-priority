use crate::noncombat_opponent_damage_draw as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyString};

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

fn text(value: &Bound<'_, PyAny>) -> Option<String> {
    value
        .is_exact_instance_of::<PyString>()
        .then(|| value.extract::<String>().ok())
        .flatten()
}

fn live_reference(value: &Bound<'_, PyAny>) -> bool {
    text(value).is_some_and(|name| !name.is_empty() && !name.starts_with('$'))
}

#[pyfunction]
fn matches_noncombat_opponent_damage_draw(text: &str) -> bool {
    rules::noncombat_opponent_draw_text(text)
}

#[pyfunction]
fn matches_one_or_more_combat_proliferate(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "whenever one or more creatures you control deal combat damage to one or more players, ",
        "proliferate."
    ))
}

#[pyfunction]
fn noncombat_opponent_damage_draw_scope(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq("damage.dealt")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("effects")?.len()? == 1
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("trigger_limit")?.is_none()
        && !program.getattr("requires_arbiter")?.is_truthy()?
        && !program
            .getattr("coverage")?
            .contains("one_or_more_event_batch")?)
}

#[pyfunction]
fn noncombat_opponent_damage_draw_declared_version(
    effect: &Bound<'_, PyAny>,
    marker: &str,
) -> PyResult<bool> {
    let version = field(effect, marker)?;
    Ok(version.is_exact_instance_of::<PyInt>() && version.eq(1)?)
}

fn committed_noncombat_amount<'py>(
    item: &Bound<'py, PyAny>,
    allow_trigger_copy: bool,
) -> PyResult<Bound<'py, PyAny>> {
    let invalid = || {
        PyValueError::new_err(
            "The private draw requires the original committed noncombat damage to an opponent",
        )
    };
    let context = item.getattr("context")?;
    let source = field(&context, "source_controller")?;
    let target = field(&context, "target")?;
    let Some(source_player) = text(&source) else {
        return Err(invalid());
    };
    let Some(target_player) = text(&target) else {
        return Err(invalid());
    };
    let underway = field(&context, "currently_resolving")?;
    let combat = field(&context, "combat")?;
    let copied = live_reference(&field(&context, "copied_from_stack")?);
    let amount = field(&context, "amount")?;
    let kind = item.getattr("kind")?;
    let permitted = kind.eq("triggered_ability")?
        || (allow_trigger_copy && copied && kind.eq("triggered_ability_copy")?);
    if !permitted
        || item.getattr("targets")?.is_truthy()?
        || !underway.is_exact_instance_of::<PyBool>()
        || !underway.is_truthy()?
        || !field(&context, "event")?.eq("damage.dealt")?
        || !live_reference(&field(&context, "event_id")?)
        || !combat.is_exact_instance_of::<PyBool>()
        || combat.is_truthy()?
        || !field(&context, "target_kind")?.eq("player")?
        || !field(&context, "target_controller")?.eq(target)?
        || !rules::distinct_known_players(&source_player, &target_player)
        || (context.contains("copied_from_stack")? && !copied)
        || (!copied && !item.getattr("controller")?.eq(source)?)
        || !amount.is_exact_instance_of::<PyInt>()
        || !amount.gt(0)?
    {
        return Err(invalid());
    }
    Ok(amount)
}

#[pyfunction]
fn matches_source_entry_nonbasic_land_damage(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "When this creature enters, it deals damage to each player equal to the number of ",
        "nonbasic lands that player controls."
    ))
}

#[pyfunction]
fn committed_noncombat_opponent_damage_amount<'py>(
    item: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    committed_noncombat_amount(item, false)
}

#[pyfunction]
fn committed_noncombat_opponent_impulse_damage_amount<'py>(
    item: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    committed_noncombat_amount(item, true)
}

#[pyfunction]
fn matches_noncombat_opponent_damage_impulse(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "whenever a source you control deals noncombat damage to an opponent, ",
        "you may exile that many cards from the top of your library. you may play those cards this turn."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        matches_one_or_more_combat_proliferate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        matches_noncombat_opponent_damage_impulse,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        committed_noncombat_opponent_impulse_damage_amount,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        matches_source_entry_nonbasic_land_damage,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        matches_noncombat_opponent_damage_draw,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        noncombat_opponent_damage_draw_scope,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        noncombat_opponent_damage_draw_declared_version,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        committed_noncombat_opponent_damage_amount,
        module
    )?)?;
    Ok(())
}
