use crate::main_phase_attack_untap as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PyMapping, PyString, PyTuple};
use std::collections::BTreeSet;

#[pyfunction]
fn main_phase_combat_material_version(text: &str) -> Option<i64> {
    rules::version(text)
}

#[pyfunction]
fn closed_main_phase_instruction_version(effect: &Bound<'_, PyAny>, field: &str) -> PyResult<i64> {
    let invalid =
        || PyValueError::new_err("Additional combat phases require their closed spell instruction");
    let Ok(mapping) = effect.cast::<PyMapping>() else {
        return Err(invalid());
    };
    if mapping.len()? != 2
        || !effect.contains("op")?
        || !effect.contains(field)?
        || !effect.get_item("op")?.eq("delayed_trigger")?
    {
        return Err(invalid());
    }
    let version = effect.get_item(field)?;
    if !version.is_exact_instance_of::<PyInt>() {
        return Err(invalid());
    }
    version.extract::<i64>().map_err(|_| invalid())
}

#[pyfunction]
fn original_main_phase_combat_program(
    program: &Bound<'_, PyAny>,
    initial_source_entry: bool,
) -> PyResult<bool> {
    let event = program.getattr("event")?;
    let zone = program.getattr("active_zone")?;
    let correct = if initial_source_entry {
        zone.eq("battlefield")?
            && (event.eq("permanent.enter.self")? || event.eq("enchantment.enter.self")?)
    } else {
        zone.eq("stack")? && event.eq("resolve")?
    };
    Ok(correct
        && !program.getattr("handlers")?.is_truthy()?
        && (if initial_source_entry {
            program.getattr("trigger_limit")?.is_none()
                && program
                    .getattr("coverage")?
                    .contains("intervening_condition")?
                && !program.getattr("requires_arbiter")?.is_truthy()?
        } else {
            program.getattr("event_condition")?.is_none()
        }))
}

#[pyfunction]
fn entry_untap_main_combat_program(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    let event = program.getattr("event")?;
    Ok(
        (event.eq("permanent.enter.self")? || event.eq("enchantment.enter.self")?)
            && program.getattr("active_zone")?.eq("battlefield")?
            && program
                .getattr("ability_id")?
                .extract::<String>()?
                .starts_with("trigger:")
            && program.getattr("event_condition")?.is_none()
            && program.getattr("trigger_limit")?.is_none()
            && !program.getattr("handlers")?.is_truthy()?
            && !program.getattr("requires_arbiter")?.is_truthy()?,
    )
}

#[pyfunction]
fn entry_untap_original_item(
    item: &Bound<'_, PyAny>,
    source: &Bound<'_, PyAny>,
    actor: &str,
) -> PyResult<bool> {
    if item.is_none() {
        return Ok(false);
    }
    let context = item.getattr("context")?;
    let kind = item.getattr("kind")?;
    let event = context.call_method1("get", ("event",))?;
    let resolving = context.call_method1("get", ("currently_resolving",))?;
    Ok(item.getattr("ref")?.eq(source.getattr("stack_ref")?)?
        && item.getattr("controller")?.eq(actor)?
        && !item.getattr("targets")?.is_truthy()?
        && resolving.is_exact_instance_of::<PyBool>()
        && resolving.is_truthy()?
        && (kind.eq("triggered_ability")?
            || (kind.eq("triggered_ability_copy")?
                && context
                    .call_method1("get", ("copied_from_stack",))?
                    .is_truthy()?))
        && (event.eq("permanent.enter")? || event.eq("enchantment.enter")?)
        && context.call_method1("get", ("to",))?.eq("battlefield")?)
}

#[pyfunction]
fn entry_untap_own_main_holds(state: &Bound<'_, PyAny>, controller: &str) -> PyResult<bool> {
    let phase = state.getattr("phase")?;
    Ok(state.getattr("active_player")?.eq(controller)?
        && !state.getattr("current_turn")?.is_none()
        && state.getattr("step")?.eq("main")?
        && (phase.eq("precombat_main")? || phase.eq("postcombat_main")?))
}

#[pyfunction]
fn original_main_phase_combat_item(
    item: &Bound<'_, PyAny>,
    source: &Bound<'_, PyAny>,
    actor: &str,
    initial_source_entry: bool,
) -> PyResult<bool> {
    if item.is_none()
        || !item.getattr("ref")?.eq(source.getattr("stack_ref")?)?
        || !item.getattr("controller")?.eq(actor)?
        || item.getattr("targets")?.is_truthy()?
    {
        return Ok(false);
    }
    let kind = item.getattr("kind")?;
    let context = item.getattr("context")?;
    let resolving = context.call_method1("get", ("currently_resolving",))?;
    if !resolving.is_exact_instance_of::<PyBool>() || !resolving.is_truthy()? {
        return Ok(false);
    }
    if initial_source_entry {
        let event = context.call_method1("get", ("event",))?;
        return Ok(kind.eq("triggered_ability")?
            && (event.eq("permanent.enter")? || event.eq("enchantment.enter")?)
            && context.call_method1("get", ("to",))?.eq("battlefield")?);
    }
    Ok(kind.eq("spell")? || kind.eq("spell_copy")?)
}

fn entry_incarnation(facts: &Bound<'_, PyAny>, source: &str) -> PyResult<String> {
    let invalid = || {
        PyValueError::new_err(
            "The entry attack follow-up requires its original public source incarnation",
        )
    };
    let event = facts.call_method1("get", ("event",))?;
    let identity = facts.call_method1("get", ("card_object_identity",))?;
    if !(event.eq("permanent.enter")? || event.eq("enchantment.enter")?)
        || !facts.call_method1("get", ("to",))?.eq("battlefield")?
        || facts.call_method1("get", ("from",))?.eq("battlefield")?
        || !identity.is_exact_instance_of::<PyString>()
    {
        return Err(invalid());
    }
    let identity = identity.extract::<String>()?;
    let valid = identity
        .rsplit_once('@')
        .is_some_and(|(physical, ordinal)| {
            physical == source
                && !physical.is_empty()
                && ordinal.parse::<u64>().is_ok_and(|value| value > 0)
        });
    if !valid {
        return Err(invalid());
    }
    Ok(identity)
}

#[pyfunction]
fn next_attack_original_source_identity(item: &Bound<'_, PyAny>) -> PyResult<String> {
    let source = item.getattr("source_object_id")?;
    let source_id = source.extract::<Option<String>>()?.unwrap_or_default();
    entry_incarnation(&item.getattr("context")?, &source_id)
}

#[pyfunction]
fn verify_next_attack_original_entry(
    context: &Bound<'_, PyAny>,
    source: Option<&str>,
) -> PyResult<()> {
    entry_incarnation(context, source.unwrap_or_default()).map(|_| ())
}

#[pyfunction]
fn entry_untap_attack_context_is_current(
    event: &Bound<'_, PyAny>,
    active: &str,
    turn_sequence: i64,
) -> PyResult<bool> {
    Ok(event.getattr("active_player")?.eq(active)?
        && event.getattr("turn_sequence")?.eq(turn_sequence)?
        && event.getattr("assignments")?.is_truthy()?)
}

#[pyfunction]
fn main_phase_timeline_validate(
    main: &Bound<'_, PyAny>,
    pending: &Bound<'_, PyAny>,
    active: &Bound<'_, PyAny>,
    reached: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let invalid = || {
        PyValueError::new_err(
            "An inserted combat requires its original main-phase boundary and queue",
        )
    };
    if !main.is_exact_instance_of::<PyString>()
        || !pending.is_exact_instance_of::<PyTuple>()
        || !reached.is_exact_instance_of::<PyBool>()
        || !active.is_none() && !active.is_exact_instance_of::<PyString>()
    {
        return Err(invalid());
    }
    let mut phases = Vec::new();
    for phase in pending.try_iter()? {
        let phase = phase?;
        if !phase.is_exact_instance_of::<PyString>() {
            return Err(invalid());
        }
        phases.push(phase.extract::<String>()?);
    }
    if let Some(issue) = rules::phase_timeline_issue(
        &main.extract::<String>()?,
        &phases,
        active.extract::<Option<String>>()?.as_deref(),
        reached.is_truthy()?,
    ) {
        return Err(PyValueError::new_err(issue));
    }
    Ok(())
}

#[pyfunction]
fn main_phase_new_insertion_allowed(active: Option<&str>) -> bool {
    rules::new_insertion_allowed(active)
}

#[pyfunction]
fn main_phase_has_reached_main(reached: bool, original: &str, next: &str) -> bool {
    rules::has_reached_main(reached, original, next)
}

#[pyfunction]
fn main_phase_timeline_wire_fields(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    let Ok(mapping) = value.cast::<PyMapping>() else {
        return Ok(false);
    };
    let keys = mapping
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect::<BTreeSet<_>>();
    let mut expected = ["main_phase", "pending", "active_phase"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if keys.contains("reached_inserted_main") {
        expected.insert("reached_inserted_main".into());
        let reached = mapping.get_item("reached_inserted_main")?;
        if !reached.is_exact_instance_of::<PyBool>() || !reached.is_truthy()? {
            return Ok(false);
        }
    }
    if keys != expected {
        return Ok(false);
    }
    let pending = mapping.get_item("pending")?;
    Ok(pending.is_instance_of::<PyTuple>() || pending.is_instance_of::<PyList>())
}

#[pyfunction]
fn main_phase_recorded_count(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyInt>() && value.gt(0)?)
}

#[pyfunction]
fn entry_next_attack_trigger_matches_turn(
    trig: &Bound<'_, PyAny>,
    actor: &str,
    sequence: i64,
) -> PyResult<bool> {
    let once = trig.getattr("once")?;
    let condition = trig.getattr("condition")?;
    Ok(once.is_exact_instance_of::<PyBool>()
        && once.is_truthy()?
        && trig.getattr("controller")?.eq(actor)?
        && trig.getattr("created_turn_sequence")?.eq(sequence)?
        && trig.getattr("expires_turn_sequence")?.eq(sequence)?
        && condition.len()? == 1
        && condition.call_method1("get", ("player",))?.eq(actor)?)
}

#[pyfunction]
fn native_untap_controlled_state(text: &str) -> Option<&'static str> {
    match text.to_ascii_lowercase().as_str() {
        "untap each enchanted permanent you control." => Some("enchanted"),
        "untap each creature you control with a counter on it." => Some("countered_creature"),
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_untap_controlled_state, module)?)?;
    module.add_function(wrap_pyfunction!(
        main_phase_combat_material_version,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        closed_main_phase_instruction_version,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        original_main_phase_combat_program,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(original_main_phase_combat_item, module)?)?;
    module.add_function(wrap_pyfunction!(entry_untap_main_combat_program, module)?)?;
    module.add_function(wrap_pyfunction!(entry_untap_original_item, module)?)?;
    module.add_function(wrap_pyfunction!(entry_untap_own_main_holds, module)?)?;
    module.add_function(wrap_pyfunction!(
        next_attack_original_source_identity,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(verify_next_attack_original_entry, module)?)?;
    module.add_function(wrap_pyfunction!(
        entry_untap_attack_context_is_current,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(main_phase_timeline_validate, module)?)?;
    module.add_function(wrap_pyfunction!(main_phase_new_insertion_allowed, module)?)?;
    module.add_function(wrap_pyfunction!(main_phase_has_reached_main, module)?)?;
    module.add_function(wrap_pyfunction!(main_phase_timeline_wire_fields, module)?)?;
    module.add_function(wrap_pyfunction!(main_phase_recorded_count, module)?)?;
    module.add_function(wrap_pyfunction!(
        entry_next_attack_trigger_matches_turn,
        module
    )?)?;
    Ok(())
}
