use crate::recruit_rules::{self, BASE_CAPABILITY, CAST_CAPABILITY, MECHANIC, OP, STAGE, Scope};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyMapping, PyString};
use std::collections::BTreeSet;

fn wire<'py>(py: Python<'py>, actor: &str, version: i64) -> PyResult<Bound<'py, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", OP)?;
    effect.set_item("player", actor)?;
    effect.set_item("version", version)?;
    Ok(effect)
}

#[pyfunction]
pub fn compiled_recruit_effect(py: Python<'_>, version: i64) -> PyResult<Bound<'_, PyDict>> {
    if Scope::read(version).is_none() {
        return Err(PyValueError::new_err("Recruit requires its closed version"));
    }
    wire(py, "$controller", version)
}

fn field<'py>(data: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    data.call_method1("get", (key,))
}

fn scope(effect: &Bound<'_, PyAny>) -> PyResult<Option<Scope>> {
    if effect.cast::<PyMapping>().is_err() {
        return Ok(None);
    }
    let version = field(effect, "version")?;
    if !version.is_exact_instance_of::<PyInt>() {
        return Ok(None);
    }
    let Some(variant) = version.extract::<i64>().ok().and_then(Scope::read) else {
        return Ok(None);
    };
    if !effect.eq(wire(effect.py(), "$controller", version.extract::<i64>()?)?)? {
        return Ok(None);
    }
    Ok(Some(variant))
}

#[pyfunction]
pub fn recruit_node_dependencies(
    effects: &Bound<'_, PyAny>,
    target_schema: &Bound<'_, PyAny>,
    mechanics: BTreeSet<String>,
) -> PyResult<Vec<&'static str>> {
    if !target_schema.is_none() || !mechanics.contains(MECHANIC) || effects.len()? != 1 {
        return Ok(Vec::new());
    }
    Ok(match scope(&effects.get_item(0)?)? {
        Some(Scope::Entry) => vec![BASE_CAPABILITY],
        Some(Scope::OpponentCast) => vec![BASE_CAPABILITY, CAST_CAPABILITY],
        None => Vec::new(),
    })
}

fn matches_registered_condition(
    conditions: &Bound<'_, PyAny>,
    freeze: &Bound<'_, PyAny>,
    condition: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let frozen = freeze.call1((condition,))?;
    conditions.call0()?.contains(frozen)
}

fn program_scope(
    program: &Bound<'_, PyAny>,
    opposing_cast_conditions: &Bound<'_, PyAny>,
    freeze: &Bound<'_, PyAny>,
) -> PyResult<Option<Scope>> {
    if program.is_none() {
        return Ok(None);
    }
    let effects = program.getattr("effects")?;
    if effects.len()? != 1 {
        return Ok(None);
    }
    let Some(scope) = scope(&effects.get_item(0)?)? else {
        return Ok(None);
    };
    if !program.getattr("event")?.eq(scope.event())?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || !program.hasattr("requires_arbiter")?
        || program.getattr("requires_arbiter")?.is_truthy()?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("coverage")?.contains(MECHANIC)?
        || !program
            .getattr("capability_dependencies")?
            .contains(BASE_CAPABILITY)?
    {
        return Ok(None);
    }
    let condition = program.getattr("event_condition")?;
    let expected = match scope {
        Scope::Entry => condition.is_none(),
        Scope::OpponentCast => {
            !condition.is_none()
                && program.getattr("trigger_limit")?.is_none()
                && program
                    .getattr("coverage")?
                    .contains("current_ability_fragment_required")?
                && program
                    .getattr("capability_dependencies")?
                    .contains(CAST_CAPABILITY)?
                && matches_registered_condition(opposing_cast_conditions, freeze, &condition)?
        }
    };
    Ok(expected.then_some(scope))
}

#[pyfunction]
pub fn recruit_program_is_closed(
    program: &Bound<'_, PyAny>,
    opposing_cast_conditions: &Bound<'_, PyAny>,
    freeze: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    Ok(program_scope(program, opposing_cast_conditions, freeze)?.is_some())
}

#[pyfunction]
pub fn recruit_program_scope_dependencies(
    program: &Bound<'_, PyAny>,
    nested: &Bound<'_, PyAny>,
    opposing_cast_conditions: &Bound<'_, PyAny>,
    freeze: &Bound<'_, PyAny>,
) -> PyResult<Vec<&'static str>> {
    let mut marked = false;
    for child in nested.try_iter()? {
        let effect = child?;
        if field(&effect, "op")?
            .extract::<String>()?
            .eq_ignore_ascii_case(OP)
        {
            marked = true;
            break;
        }
    }
    if !marked {
        return Ok(Vec::new());
    }
    match program_scope(program, opposing_cast_conditions, freeze)? {
        Some(Scope::Entry) => Ok(vec![BASE_CAPABILITY]),
        Some(Scope::OpponentCast) => Ok(vec![BASE_CAPABILITY, CAST_CAPABILITY]),
        None => Err(PyValueError::new_err(
            "Recruit requires a complete standalone self-entry program or its registered opposing cast trigger",
        )),
    }
}

#[pyfunction]
pub fn validate_recruit_continuation(
    effect: &Bound<'_, PyAny>,
    actor: &Bound<'_, PyAny>,
) -> PyResult<String> {
    let invalid = || {
        PyValueError::new_err("Recruit continuation does not match its bound participant and stage")
    };
    let stage = field(effect, STAGE)?;
    if !stage.is_exact_instance_of::<PyString>() || !actor.is_exact_instance_of::<PyString>() {
        return Err(invalid());
    }
    let stage: String = stage.extract()?;
    let actor: String = actor.extract()?;
    let fields = recruit_rules::stage_fields(&stage).ok_or_else(invalid)?;
    let keys: BTreeSet<String> = effect
        .cast::<PyMapping>()?
        .keys()?
        .extract::<Vec<_>>()?
        .into_iter()
        .collect();
    let expected = ["op", "version", "player", STAGE]
        .into_iter()
        .chain(fields.iter().copied())
        .collect::<BTreeSet<_>>();
    let version = field(effect, "version")?;
    if keys.iter().map(String::as_str).collect::<BTreeSet<_>>() != expected
        || !effect.get_item("op")?.eq(OP)?
        || !effect.get_item("player")?.eq(actor.as_str())?
        || !version.is_exact_instance_of::<PyInt>()
        || !version.eq(1)?
        || actor.is_empty()
        || actor.starts_with('$')
    {
        return Err(invalid());
    }
    Ok(stage)
}

fn entry_witness(item: &Bound<'_, PyAny>, facts: &Bound<'_, PyAny>) -> PyResult<bool> {
    let incarnation = field(facts, "card_zone_change_counter")?;
    let source = item.getattr("source_object_id")?;
    let identity = field(facts, "card_object_identity")?;
    Ok(field(facts, "event")?.eq("permanent.enter")?
        && !field(facts, "from")?.eq("battlefield")?
        && field(facts, "to")?.eq("battlefield")?
        && source.is_truthy()?
        && incarnation.is_exact_instance_of::<PyInt>()
        && incarnation.ge(1)?
        && identity.eq(format!("{}@{}", source.str()?, incarnation.str()?))?)
}

fn committed_cast_witness(
    item: &Bound<'_, PyAny>,
    facts: &Bound<'_, PyAny>,
    actor: &str,
) -> PyResult<bool> {
    if !field(facts, "event")?.eq("spell.cast")?
        || !item.getattr("source_object_id")?.is_truthy()?
    {
        return Ok(false);
    }
    for key in ["stack", "object_id", "logical_object_id"] {
        let value = field(facts, key)?;
        if !value.is_exact_instance_of::<PyString>() || !value.is_truthy()? {
            return Ok(false);
        }
    }
    let controller = field(facts, "controller")?;
    let types = field(facts, "types")?;
    if !controller.is_exact_instance_of::<PyString>() || types.is_none() {
        return Ok(false);
    }
    let copy_from = field(facts, "copied_from_stack")?;
    let copied = copy_from.is_exact_instance_of::<PyString>() && copy_from.is_truthy()?;
    if facts.contains("copied_from_stack")? && !copied {
        return Ok(false);
    }
    Ok(recruit_rules::valid_cast_witness(
        &controller.extract::<String>()?,
        actor,
        copied,
        types.extract::<Vec<String>>()?,
    ))
}

#[pyfunction]
pub fn bind_registered_recruit<'py>(
    item: &Bound<'py, PyAny>,
    effect: &Bound<'py, PyAny>,
    program: &Bound<'py, PyAny>,
    opposing_cast_conditions: &Bound<'py, PyAny>,
    freeze: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let invalid = || PyValueError::new_err("Recruit requires its registered self-entry occurrence");
    let Some(scope) = program_scope(program, opposing_cast_conditions, freeze)? else {
        return Err(invalid());
    };
    let controller = item.getattr("controller")?;
    let actor: String = controller.extract()?;
    let context = item.getattr("context")?;
    let witness = match scope {
        Scope::Entry => entry_witness(item, &context)?,
        Scope::OpponentCast => {
            let occurrence = field(&context, "intervening_condition")?;
            committed_cast_witness(item, &context, &actor)?
                && freeze
                    .call1((occurrence,))?
                    .eq(freeze.call1((program.getattr("event_condition")?,))?)?
        }
    };
    if !witness
        || !item.getattr("kind")?.eq("triggered_ability")?
        || item.getattr("targets")?.is_truthy()?
        || !field(effect, "player")?.eq(&controller)?
    {
        return Err(invalid());
    }
    let py = item.py();
    if !effect.contains(STAGE)? {
        let version = if scope == Scope::Entry { 1 } else { 2 };
        let provided_version = field(effect, "version")?;
        if !provided_version.is_exact_instance_of::<PyInt>()
            || !freeze
                .call1((effect,))?
                .eq(freeze.call1((wire(py, &actor, version)?,))?)?
        {
            return Err(PyValueError::new_err(
                "Recruit requires its exact compiled instruction",
            ));
        }
        let staged = wire(py, &actor, 1)?;
        staged.set_item(STAGE, "draw")?;
        return Ok(staged.into_any());
    }
    validate_recruit_continuation(effect, &controller)?;
    Ok(effect.clone())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(compiled_recruit_effect, module)?)?;
    module.add(
        "OPPOSING_CAST_RECRUIT_TEMPLATE",
        recruit_rules::CAST_TEMPLATE,
    )?;
    module.add_function(wrap_pyfunction!(recruit_node_dependencies, module)?)?;
    module.add_function(wrap_pyfunction!(recruit_program_is_closed, module)?)?;
    module.add_function(wrap_pyfunction!(
        recruit_program_scope_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(validate_recruit_continuation, module)?)?;
    module.add_function(wrap_pyfunction!(bind_registered_recruit, module)?)?;
    Ok(())
}
