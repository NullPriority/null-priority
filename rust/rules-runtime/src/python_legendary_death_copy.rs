//! Closed copy authority for a prior controlled legendary creature departure.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyString};

use crate::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, string, truth, tuple, values,
};

pub(super) const NEW_CAP: &str = "token.creation.other_controlled_legendary_death_copy";
const CAP: &str = "zone.exile.committed_death_linked_token";
const SOURCE_CAP: &str = "token.creation.nontoken_source_death_artifact_copy";
const NEW_TEMPLATE: &str = "other-controlled-legendary-death-copiable-token-v1";
const RECIPES: &str = "quorune.token_copy_recipes";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const DEATH: &str = "creature.dies";
const SELF_DEATH: &str = "creature.dies.self";

fn error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn cap_tuple<'py>(py: Python<'py>, items: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &items
            .iter()
            .map(|item| string(py, item))
            .collect::<Vec<_>>(),
    )
}
fn valid_string(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && truth(value)?)
}
fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "FrozenMap", (value,), None)
}
fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "thaw_value", (frozen(value)?,), None)
}
fn same(left: &Value<'_>, right: &Value<'_>) -> PyResult<bool> {
    frozen(left)?.eq(frozen(right)?)
}
fn truth_attr(value: &Value<'_>, name: &str) -> PyResult<bool> {
    truth(&value.getattr(name)?)
}
fn ability_error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, RECIPES, "TokenCopyRecipeError").and_then(|class| class.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(failure) => failure,
    }
}

fn marked_condition(py: Python<'_>) -> PyResult<Value<'_>> {
    let tests = [
        fields!(py,"field"=>"types","op"=>"contains_any","value"=>PyList::new(py,["creature"])?),
        fields!(py,"field"=>"supertypes","op"=>"contains_any","value"=>PyList::new(py,["legendary"])?),
        fields!(py,"field"=>"controller","op"=>"eq","value"=>"$source.controller"),
        fields!(py,"field"=>"card","op"=>"ne","value"=>"$source.ref"),
    ];
    Ok(fields!(py,"all"=>PyList::new(py,tests)?).into_any())
}
fn marked_effect<'py>(
    py: Python<'py>,
    color: &str,
    subtype: &str,
    power: i64,
    toughness: i64,
) -> PyResult<Value<'py>> {
    let exception = fields!(py,"schema_version"=>10,"remove_legendary"=>true,"add_subtypes"=>(subtype,),"add_colors"=>(color,),
        "power"=>power,"toughness"=>toughness);
    let exception = call(py, RECIPES, "TokenCopyExceptionSpec", (), Some(&exception))?;
    let recipe = call(
        py,
        RECIPES,
        "TokenCopyRecipeSpec",
        ("event_object",),
        Some(&fields!(py,"exception"=>&exception)),
    )?;
    Ok(fields!(py,"op"=>"create_token","controller"=>"$controller","quantity"=>1,"copy_spec"=>recipe.call_method0("to_dict")?).into_any())
}
fn copied_legendary_scope<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    cap_tuple(
        py,
        &[
            NEW_CAP,
            "token.creation.fixed_copy",
            "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        ],
    )
}
fn qualified_recipe(outer: &Value<'_>) -> PyResult<bool> {
    let data = get(outer, "copy_spec")?;
    if !map(&data)? || !get(&data, "origin")?.eq("event_object")? {
        return Ok(false);
    }
    let exception = get(&data, "exception")?;
    Ok(map(&exception)? && get(&exception, "schema_version")?.eq(10)?)
}
fn dependency<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let provenance = program.getattr("provenance")?;
    let marked = get(&provenance, "template_id")?.eq(NEW_TEMPLATE)?;
    let effects = program.getattr("effects")?;
    let mut count = 0;
    let handlers = program.getattr("handlers")?;
    for nested in call(
        py,
        "quorune.rules.effect_shape_walkers",
        "nested_effects",
        ((&effects, &handlers),),
        None,
    )?
    .try_iter()?
    {
        if qualified_recipe(&nested?)? {
            count += 1;
        }
    }
    if !marked
        && count == 0
        && !program
            .getattr("capability_dependencies")?
            .contains(NEW_CAP)?
    {
        return tuple(py, &[]);
    }
    if !marked
        || count != 1
        || effects.len()? != 1
        || !qualified_recipe(&effects.get_item(0)?)?
        || truth(&handlers)?
        || !program.getattr("event")?.eq(DEATH)?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || !same(&program.getattr("event_condition")?, &marked_condition(py)?)?
    {
        return Err(error(
            "Legendary death copying requires the original other controlled creature departure",
        ));
    }
    let effect = effects.get_item(0)?;
    if !exact_fields(&effect, &["op", "controller", "quantity", "copy_spec"])?
        || !get(&effect, "op")?.eq("create_token")?
        || !get(&effect, "controller")?.eq("$controller")?
        || !exact_int(&get(&effect, "quantity")?, 1)?
    {
        return Err(error(
            "Legendary death copying requires one original controller token",
        ));
    }
    let class = attr(py, RECIPES, "TokenCopyRecipeSpec")?;
    class.call_method1("from_dict", (get(&effect, "copy_spec")?,))?;
    copied_legendary_scope(py)
}

fn has_death_subscription(host: &Value<'_>, event: &str, cap: &str) -> PyResult<bool> {
    truth(&call(
        host.py(),
        "quorune.rules.event_subscriptions",
        "event_has_capability_subscriber",
        (host, event, cap),
        None,
    )?)
}
fn retains(host: &Value<'_>, include_legendary: bool) -> PyResult<bool> {
    Ok(has_death_subscription(host, DEATH, CAP)?
        || has_death_subscription(host, SELF_DEATH, SOURCE_CAP)?
        || (include_legendary && has_death_subscription(host, DEATH, NEW_CAP)?))
}
fn retain_candidate(
    host: &Value<'_>,
    card: &Value<'_>,
    departure_values: &Value<'_>,
) -> PyResult<bool> {
    let py = host.py();
    if !card.getattr("zone")?.eq("battlefield")? {
        return Ok(false);
    }
    if !truth_attr(card, "is_token")? && retains(host, false)? {
        return Ok(true);
    }
    let line = get(departure_values, "type_line")?;
    let text = if truth(&line)? {
        call(py, "builtins", "str", (line,), None)?
    } else {
        string(py, "")
    };
    let facts = call(
        py,
        "quorune.characteristic_evaluation",
        "type_parts",
        (text,),
        None,
    )?;
    Ok(facts.get_item(0)?.contains("creature")?
        && facts.get_item(2)?.contains("legendary")?
        && has_death_subscription(host, DEATH, NEW_CAP)?)
}
fn observed_receipt<'py>(event: &Value<'py>) -> PyResult<Value<'py>> {
    let py = event.py();
    let incarnation = get(event, "card_object_identity")?;
    let source = get(event, "card")?;
    let shape = get(event, "copiable_snapshot")?;
    let failure = || {
        ability_error(
            py,
            "Legendary death copying lost the exact prior battlefield copy values",
        )
    };
    if !valid_string(&incarnation)?
        || !valid_string(&source)?
        || !map(&shape)?
        || !exact_fields(
            &shape,
            &[
                "oracle_id",
                "printed_name",
                "annotations",
                "characteristics",
            ],
        )?
        || !map(&get(&shape, "characteristics")?)?
        || !get(event, "from")?.eq("battlefield")?
        || !get(event, "to")?.eq("graveyard")?
        || !get(event, "types")?.contains("creature")?
        || !get(event, "supertypes")?.contains("legendary")?
        || !valid_string(&get(event, "controller")?)?
    {
        return Err(failure());
    }
    let segments = incarnation.call_method1("rpartition", ("@",))?;
    let object = segments.get_item(0)?;
    let annotations = get(&shape, "annotations")?;
    if !truth(&segments.get_item(1)?)?
        || !truth(&segments.get_item(2)?.call_method0("isdigit")?)?
        || !valid_string(&object)?
        || !map(&annotations)?
        || !get(&annotations, "copied_from")?.eq(&object)?
    {
        return Err(failure());
    }
    Ok(fields!(py,"object_id"=>object,"logical_object_id"=>incarnation,"ref"=>source,"zone"=>"battlefield","snapshot"=>thaw(&shape)?).into_any())
}
fn chosen_reference<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    recipe: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    let context = item.getattr("context")?;
    let kind = item.getattr("kind")?;
    let copied = kind.eq("triggered_ability_copy")?;
    let failure = || {
        ability_error(
            py,
            "Legendary death copying needs its original trusted resolving occurrence",
        )
    };
    if (!copied && !kind.eq("triggered_ability")?)
        || program.is_none()
        || !truth(&dependency(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !get(&context, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&context, "event")?.eq(DEATH)?
        || truth_attr(item, "targets")?
        || !host
            .getattr("active_seats")?
            .contains(item.getattr("controller")?)?
    {
        return Err(failure());
    }
    let descriptor = get(&program.getattr("effects")?.get_item(0)?, "copy_spec")?;
    if !same(&recipe.call_method0("to_dict")?, &descriptor)? {
        return Err(failure());
    }
    let facts = context.call_method1("get", ("event_context", &context))?;
    let original = get(&context, "source_logical_object_id")?;
    let sealed = observed_receipt(&facts)?;
    if !valid_string(&original)?
        || original.eq(get(&sealed, "logical_object_id")?)?
        || (!copied && !get(&facts, "controller")?.eq(item.getattr("controller")?)?)
        || (copied && !valid_string(&get(&context, "copied_from_stack")?)?)
    {
        return Err(failure());
    }
    Ok(sealed)
}

#[pyclass]
pub(crate) struct LegendaryDeathCopy;

#[pymethods]
impl LegendaryDeathCopy {
    #[staticmethod]
    fn condition(py: Python<'_>) -> PyResult<Value<'_>> {
        marked_condition(py)
    }
    #[staticmethod]
    fn effect<'py>(
        py: Python<'py>,
        color: &str,
        subtype: &str,
        power: i64,
        toughness: i64,
    ) -> PyResult<Value<'py>> {
        marked_effect(py, color, subtype, power, toughness)
    }
    #[staticmethod]
    fn can_retain(host: &Value<'_>) -> PyResult<bool> {
        retains(host, true)
    }
    #[staticmethod]
    fn retain_candidate(host: &Value<'_>, card: &Value<'_>, prior: &Value<'_>) -> PyResult<bool> {
        retain_candidate(host, card, prior)
    }
    #[staticmethod]
    fn scope<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
        copied_legendary_scope(py)
    }
    #[staticmethod]
    fn dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        dependency(program)
    }
    #[staticmethod]
    fn reference<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        recipe: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        chosen_reference(host, item, recipe)
    }
}
