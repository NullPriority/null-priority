//! Untargeted goad of the sealed combat-damage recipient's current creatures.
use np_python_bridge::python_scalar_bridge::{Value, call, exact_int, fields, get, map, string, truth, tuple};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyString};

const CAP: &str = "combat.goad.combat_damage_recipient_creatures";
const MECHANIC: &str = "combat-recipient-creature-goad";
const EQUIPMENT_CAP: &str = "combat.goad.self_or_equipped_combat_recipient";
const EQUIPMENT_MECHANIC: &str = "self-or-equipped-combat-recipient-goad";
const EQUIPMENT_CONTEXT: &str = "self_or_equipped_goad_occurrence";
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
fn equipment_condition(py: Python<'_>) -> PyResult<Value<'_>> {
    let identity = [
        fields!(py, "field" => "source_logical_object_id", "op" => "eq",
                "value" => "$source.logical_object_id")
        .into_any(),
        fields!(py, "field" => "source_attachment_target_ref", "op" => "eq",
                "value" => "$context.source")
        .into_any(),
    ];
    let rows = [
        fields!(py, "any" => tuple(py, &identity)?).into_any(),
        fields!(py, "field" => "source_zone", "op" => "eq", "value" => "battlefield").into_any(),
        fields!(py, "field" => "target_kind", "op" => "eq", "value" => "player").into_any(),
        fields!(py, "field" => "combat", "op" => "truthy", "value" => true).into_any(),
        fields!(py, "field" => "source_types", "op" => "contains_any", "value" => vec!["creature"])
            .into_any(),
    ];
    Ok(fields!(py, "all" => tuple(py, &rows)?).into_any())
}

fn matches_equipment_text(text: &str) -> bool {
    text.trim().eq_ignore_ascii_case(concat!(
        "Whenever this creature or equipped creature deals combat damage to a player, ",
        "goad each creature that player controls."
    ))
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
fn caps(py: Python<'_>, equipment: bool) -> PyResult<Value<'_>> {
    let mut required = vec![
        string(py, CAP),
        string(py, "combat.goad.fixed_instruction"),
        string(py, "trigger.event.normalized_damage"),
        string(py, "trigger.placement.apnap"),
    ];
    if equipment {
        required.push(string(py, EQUIPMENT_CAP));
    }
    tuple(py, &required)
}
fn compile<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let text = string(py, " ")
        .call_method1("join", (body.call_method0("split")?,))?
        .call_method0("casefold")?;
    let event_condition = binding.getattr("event_condition")?;
    let equipment = same(&event_condition, &equipment_condition(py)?)?;
    if !text.eq("goad each creature that player controls.")?
        || !binding.getattr("body")?.eq(body)?
        || !binding
            .getattr("event")?
            .getattr("value")?
            .eq("damage.dealt")?
        || !binding.getattr("active_zone")?.eq("battlefield")?
        || (!equipment && !same(&event_condition, &condition(py)?)?)
    {
        return Ok(py.None().into_bound(py));
    }
    let mut mechanics = vec![string(py, "fixed-goad"), string(py, MECHANIC)];
    if equipment {
        mechanics.push(string(py, EQUIPMENT_MECHANIC));
    }
    let result = tuple(
        py,
        &[
            string(py, TEMPLATE),
            tuple(py, &[effect(py)?])?,
            py.None().into_bound(py),
            tuple(py, &mechanics)?,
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
    caps(py, mechanics.contains(EQUIPMENT_MECHANIC)?)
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
    if !marked && !caps_declared.contains(CAP)? && !caps_declared.contains(EQUIPMENT_CAP)? {
        return tuple(py, &[]);
    }
    let coverage = program.getattr("coverage")?;
    let equipment = coverage.contains(EQUIPMENT_MECHANIC)?;
    let expected_condition = if equipment {
        equipment_condition(py)?
    } else {
        condition(py)?
    };
    if effects.len()? != 1
        || !exact_effect(&effects.get_item(0)?)?
        || !program.getattr("event")?.eq("damage.dealt")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !same(&program.getattr("event_condition")?, &expected_condition)?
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
    caps(py, equipment)
}

fn capture_equipment<'py>(
    host: &Value<'py>,
    source: &Value<'py>,
    program: &Value<'py>,
    event: &str,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if !program.getattr("coverage")?.contains(EQUIPMENT_MECHANIC)? {
        return Ok(PyDict::new(py).into_any());
    }
    let fail = || PyValueError::new_err("Combat goad lost its original equipment or combat dealer");
    if event != "damage.dealt" || !truth(&runtime(program)?)? {
        return Err(fail());
    }
    let logical_dealer = get(context, "source_logical_object_id")?;
    let source_id = source.getattr("object_id")?;
    let self_dealt = logical_dealer.eq(source.getattr("logical_object_id")?)?;
    if !self_dealt {
        let attached = host
            .getattr("state")?
            .getattr("cards")?
            .call_method1("get", (source.getattr("attached_to")?,))?;
        if attached.is_none() || !logical_dealer.eq(attached.getattr("logical_object_id")?)? {
            return Err(fail());
        }
    }
    let receipt = fields!(py, "dealer" => get(context, "source_identity_key")?,
        "event" => get(context, "event_id")?, "equipment" => source_id,
        "target" => get(context, "target")?);
    let result = PyDict::new(py);
    result.set_item(EQUIPMENT_CONTEXT, receipt)?;
    Ok(result.into_any())
}

fn equipped_occurrence_matches(item: &Value<'_>, context: &Value<'_>) -> PyResult<bool> {
    let observed = get(context, EQUIPMENT_CONTEXT)?;
    Ok(map(&observed)?
        && get(&observed, "dealer")?.eq(get(context, "source_identity_key")?)?
        && get(&observed, "event")?.eq(get(context, "event_id")?)?
        && get(&observed, "equipment")?.eq(item.getattr("source_object_id")?)?
        && get(&observed, "target")?.eq(get(context, "target")?)?)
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
    let equipment =
        !program.is_none() && program.getattr("coverage")?.contains(EQUIPMENT_MECHANIC)?;
    let matches_dealer = if equipment {
        equipped_occurrence_matches(item, &context)?
    } else {
        get(&context, "source_controller")?.eq(&actor)?
    };
    if program.is_none()
        || !truth(&runtime(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !(kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
        || !get(&context, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&context, "event")?.eq("damage.dealt")?
        || !get(&context, "combat")?.is(&PyBool::new(py, true))
        || !get(&context, "target_kind")?.eq("player")?
        || !target.eq(get(&context, "player")?)?
        || !matches_dealer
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
    fn equipment_draw_condition<'py>(py: Python<'py>, text: &str) -> PyResult<Value<'py>> {
        let normalized = text.trim().to_ascii_lowercase();
        let relation = normalized
            .strip_prefix("whenever this creature or ")
            .and_then(|s| {
                s.strip_suffix(" creature deals combat damage to a player, draw a card.")
            });
        if matches!(relation, Some("equipped" | "enchanted")) {
            equipment_condition(py)
        } else {
            Ok(py.None().into_bound(py))
        }
    }
    #[staticmethod]
    fn equipment_binding_condition<'py>(py: Python<'py>, text: &str) -> PyResult<Value<'py>> {
        if matches_equipment_text(text) {
            equipment_condition(py)
        } else {
            Ok(py.None().into_bound(py))
        }
    }
    #[staticmethod]
    fn capture_equipment<'py>(
        host: &Value<'py>,
        source: &Value<'py>,
        program: &Value<'py>,
        event: &str,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        capture_equipment(host, source, program, event, context)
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
