//! Untargeted goad of the sealed combat-damage recipient's current creatures.
use crate::python_scalar_bridge::{Value, call, exact_int, fields, get, map, string, truth, tuple};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyString};

const CAP: &str = "combat.goad.combat_damage_recipient_creatures";
const MECHANIC: &str = "combat-recipient-creature-goad";
const TEMPLATE: &str = "combat-damage-recipient-creature-goad-v1";

fn condition(py: Python<'_>) -> PyResult<Value<'_>> {
    let rows = [
        fields!(py, "field" => "source_controller", "op" => "eq", "value" => "$source.controller")
            .into_any(),
        fields!(py, "field" => "target_kind", "op" => "eq", "value" => "player").into_any(),
        fields!(py, "field" => "combat", "op" => "truthy", "value" => true).into_any(),
        fields!(py, "field" => "source_types", "op" => "contains_any", "value" => vec!["creature"])
            .into_any(),
    ];
    Ok(fields!(py, "all" => tuple(py, &rows)?).into_any())
}
fn effect(py: Python<'_>) -> PyResult<Value<'_>> {
    let args = fields!(py, "zones" => ("battlefield",), "types_all" => ("creature",), "controller" => "$context.target");
    let query = call(
        py,
        "quorune.object_predicate",
        "ObjectQuerySpec",
        (),
        Some(&args),
    )?;
    Ok(fields!(py, "op" => "goad", "schema_version" => 2, "predicate" => query.call_method0("to_dict")?).into_any())
}
fn freeze<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "quorune.replacement.immutable",
        "FrozenMap",
        (value,),
        None,
    )
}
fn same(value: &Value<'_>, expected: &Value<'_>) -> PyResult<bool> {
    if !map(value)? || !map(expected)? {
        return Ok(false);
    }
    Ok(freeze(value)?.eq(freeze(expected)?)?)
}
fn exact_effect(value: &Value<'_>) -> PyResult<bool> {
    Ok(map(value)?
        && exact_int(&get(value, "schema_version")?, 2)?
        && same(value, &effect(value.py())?)?)
}
fn caps(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(
        py,
        &[
            string(py, CAP),
            string(py, "combat.goad.fixed_instruction"),
            string(py, "trigger.event.normalized_damage"),
            string(py, "trigger.placement.apnap"),
        ],
    )
}
fn compile<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let text = string(py, " ")
        .call_method1("join", (body.call_method0("split")?,))?
        .call_method0("casefold")?;
    if !text.eq("goad each creature that player controls.")?
        || !binding.getattr("body")?.eq(body)?
        || !binding
            .getattr("event")?
            .getattr("value")?
            .eq("damage.dealt")?
        || !binding.getattr("active_zone")?.eq("battlefield")?
        || !same(&binding.getattr("event_condition")?, &condition(py)?)?
    {
        return Ok(py.None().into_bound(py));
    }
    let result = tuple(
        py,
        &[
            string(py, TEMPLATE),
            tuple(py, &[effect(py)?])?,
            py.None().into_bound(py),
            tuple(py, &[string(py, "fixed-goad"), string(py, MECHANIC)])?,
        ],
    )?;
    tuple(py, &[result, PyBool::new(py, true).as_any().clone()])
}
fn node<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 1
        || !target.is_none()
        || !mechanics.contains(MECHANIC)?
        || !exact_effect(&effects.get_item(0)?)?
    {
        return tuple(py, &[]);
    }
    caps(py)
}
fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let caps_declared = program.getattr("capability_dependencies")?;
    let mut marked = false;
    for row in effects.try_iter()? {
        let row = row?;
        if map(&row)? && get(&row, "op")?.eq("goad")? {
            let predicate = get(&row, "predicate")?;
            if map(&predicate)? && get(&predicate, "controller")?.eq("$context.target")? {
                marked = true;
            }
        }
    }
    if !marked && !caps_declared.contains(CAP)? {
        return tuple(py, &[]);
    }
    if effects.len()? != 1
        || !exact_effect(&effects.get_item(0)?)?
        || !program.getattr("event")?.eq("damage.dealt")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !same(&program.getattr("event_condition")?, &condition(py)?)?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.len()? != 0
        || !program.getattr("trigger_limit")?.is_none()
        || !program.getattr("coverage")?.contains(MECHANIC)?
        || !program
            .getattr("coverage")?
            .contains("current_ability_fragment_required")?
        || program
            .getattr("coverage")?
            .contains("one_or_more_event_batch")?
    {
        return Err(PyValueError::new_err(
            "Goad requires one original creature combat hit to a player",
        ));
    }
    caps(py)
}
fn bind<'py>(host: &Value<'py>, item: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    if !map(raw)? || !get(raw, "op")?.eq("goad")? {
        return Ok(raw.clone());
    }
    let predicate = get(raw, "predicate")?;
    if !map(&predicate)? || !get(&predicate, "controller")?.eq("$context.target")? {
        return Ok(raw.clone());
    }
    let fail = || PyValueError::new_err("Combat goad lost its exact committed damage recipient");
    if !exact_effect(raw)? || item.is_none() {
        return Err(fail());
    }
    let context = item.getattr("context")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    let kind = item.getattr("kind")?;
    let actor = item.getattr("controller")?;
    let target = get(&context, "target")?;
    let dealt = get(&context, "amount")?;
    let occurrence = get(&context, "event_id")?;
    if program.is_none()
        || !truth(&runtime(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !(kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
        || !get(&context, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&context, "event")?.eq("damage.dealt")?
        || !get(&context, "combat")?.is(&PyBool::new(py, true))
        || !get(&context, "target_kind")?.eq("player")?
        || !target.eq(get(&context, "player")?)?
        || !get(&context, "source_controller")?.eq(actor)?
        || !get(&context, "source_types")?.contains("creature")?
        || !occurrence.get_type().is(&py.get_type::<PyString>())
        || !truth(&occurrence)?
        || !host
            .getattr("state")?
            .getattr("stack")?
            .get_item(-1)?
            .is(item)
        || !dealt.get_type().is(&py.get_type::<PyInt>())
        || dealt.extract::<i64>()? <= 0
    {
        return Err(fail());
    }
    if !host.getattr("active_seats")?.contains(target)? {
        return Ok(py.None().into_bound(py));
    }
    Ok(raw.clone())
}

#[pyclass(frozen)]
pub struct CombatRecipientGoad;
#[pymethods]
impl CombatRecipientGoad {
    #[staticmethod]
    fn condition<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        condition(py)
    }
    #[staticmethod]
    fn compile<'py>(
        binding: &Bound<'py, PyAny>,
        body: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        compile(binding, body)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Bound<'py, PyAny>,
        target: &Bound<'py, PyAny>,
        mechanics: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        node(effects, target, mechanics)
    }
    #[staticmethod]
    fn runtime<'py>(program: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        runtime(program)
    }
    #[staticmethod]
    fn bind<'py>(
        host: &Bound<'py, PyAny>,
        item: &Bound<'py, PyAny>,
        raw: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        bind(host, item, raw)
    }
}
