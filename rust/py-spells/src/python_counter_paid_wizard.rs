//! Counter a spell, then conditionally schedule its actual paid mana.
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, string, truth, tuple,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PyString};

const CAP: &str = "stack.counter.wizard_paid_mana_next_main";
const MECHANIC: &str = "counter-wizard-paid-mana-next-main";
const TEMPLATE: &str = "counter-wizard-paid-mana-next-main-v1";
const OP: &str = "resolve_stack_counter_followup";
const INITIAL: i64 = 8;
const AFTER: i64 = 9;
const RECEIPT: &str = "countered_target_paid_mana_receipt";
fn fail(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn frozen<'py>(v: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        v.py(),
        "quorune.replacement.immutable",
        "FrozenMap",
        (v,),
        None,
    )
}
fn same(a: &Value<'_>, b: &Value<'_>) -> PyResult<bool> {
    if !map(a)? || !map(b)? {
        return Ok(false);
    }
    Ok(frozen(a)?.eq(frozen(b)?)?)
}
fn effect(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py,"op"=>OP,"schema_version"=>INITIAL,"stack"=>"$target.0").into_any())
}
fn schema(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py,"zones"=>vec!["stack"],"categories"=>vec!["spell"],"source_exclusion"=>true,"count"=>1).into_any())
}
fn caps(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(
        py,
        &[
            string(py, CAP),
            string(py, "stack.counter.controller_followup"),
            string(py, "stack.counter.effect"),
            string(py, "target.revalidate_resolution"),
            string(py, "casting.payment.mana_unit_counts"),
            string(py, "mana.production.fixed_resolution"),
            string(py, "trigger.placement.apnap"),
        ],
    )
}
fn exact_raw(value: &Value<'_>) -> PyResult<bool> {
    Ok(map(value)?
        && exact_int(&get(value, "schema_version")?, INITIAL)?
        && same(value, &effect(value.py())?)?)
}
fn compile<'py>(py: Python<'py>, text: &str) -> PyResult<Value<'py>> {
    let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
    if !normalized.eq_ignore_ascii_case("counter target spell. if you control a wizard, add an amount of {c} equal to the amount of mana spent to cast that spell at the beginning of your next main phase.") { return Ok(py.None().into_bound(py)); }
    tuple(
        py,
        &[
            string(py, TEMPLATE),
            tuple(py, &[effect(py)?])?,
            schema(py)?,
            tuple(
                py,
                &[
                    string(py, MECHANIC),
                    string(py, "counter"),
                    string(py, "cr-115-targets"),
                ],
            )?,
        ],
    )
}
fn node<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 1
        || !mechanics.contains(MECHANIC)?
        || !exact_raw(&effects.get_item(0)?)?
        || !same(target, &schema(py)?)?
        || !exact_int(&get(target, "count")?, 1)?
        || !get(target, "source_exclusion")?.is(&PyBool::new(py, true))
    {
        return tuple(py, &[]);
    }
    caps(py)
}
fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let mut marked = false;
    for value in effects.try_iter()? {
        let value = value?;
        if map(&value)? && exact_int(&get(&value, "schema_version")?, INITIAL)? {
            marked = true;
        }
    }
    if !marked && !program.getattr("capability_dependencies")?.contains(CAP)? {
        return tuple(py, &[]);
    }
    let result = node(
        &effects,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
    )?;
    if !truth(&result)?
        || !program.getattr("event")?.eq("resolve")?
        || !program.getattr("active_zone")?.eq("stack")?
        || !program
            .getattr("ability_id")?
            .extract::<String>()?
            .starts_with("spell:")
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.len()? != 0
        || !program.getattr("trigger_limit")?.is_none()
    {
        return Err(fail(
            "The paid-mana counter requires its original complete spell",
        ));
    }
    Ok(result)
}
fn frame<'py>(host: &Value<'py>, item: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    if item.is_none() {
        return Err(fail("The paid-mana counter lost its resolving source"));
    }
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    let kind = item.getattr("kind")?;
    if program.is_none()
        || !truth(&runtime(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !(kind.eq("spell")? || kind.eq("spell_copy")?)
        || !get(&item.getattr("context")?, "currently_resolving")?.is(&PyBool::new(py, true))
        || !host
            .getattr("state")?
            .getattr("stack")?
            .get_item(-1)?
            .is(item)
    {
        return Err(fail(
            "The paid-mana counter requires its trusted resolving source",
        ));
    }
    Ok(())
}
fn canonical_receipt<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let context = item.getattr("context")?;
    let receipt = get(&context, RECEIPT)?;
    if !map(&receipt)?
        || !exact_fields(
            &receipt,
            &[
                "schema_version",
                "source_stack",
                "target_stack",
                "target_stack_id",
                "paid_mana",
                "controller",
            ],
        )?
        || !exact_int(&get(&receipt, "schema_version")?, 1)?
        || !get(&receipt, "source_stack")?.eq(item.getattr("ref")?)?
        || !get(&receipt, "controller")?.eq(item.getattr("controller")?)?
        || !item
            .getattr("targets")?
            .contains(get(&receipt, "target_stack")?)?
    {
        return Err(fail(
            "The paid-mana counter lost its target payment receipt",
        ));
    }
    for field in ["target_stack", "target_stack_id"] {
        let value = get(&receipt, field)?;
        if !value.get_type().is(&py.get_type::<PyString>()) || !truth(&value)? {
            return Err(fail("The target payment receipt lost its identity"));
        }
    }
    let target = get(&receipt, "target_stack")?.extract::<String>()?;
    let snapshot = get(&get(&context, "target_snapshots")?, &target)?;
    if !map(&snapshot)? || !get(&snapshot, "stack_id")?.eq(get(&receipt, "target_stack_id")?)? {
        return Err(fail(
            "The saved payment receipt changed its original stack incarnation",
        ));
    }
    let paid = get(&receipt, "paid_mana")?;
    if !paid.get_type().is(&py.get_type::<PyInt>()) || paid.lt(0)? {
        return Err(fail("The target payment receipt has an invalid amount"));
    }
    Ok(receipt)
}
fn bind<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    raw: &Value<'py>,
    target_ref: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if !map(raw)? || !get(raw, "op")?.eq(OP)? {
        return Ok(raw.clone());
    }
    let version = get(raw, "schema_version")?;
    if exact_int(&version, AFTER)? {
        return schedule(host, item, raw);
    }
    if !exact_int(&version, INITIAL)? {
        return Ok(raw.clone());
    }
    if !exact_raw(raw)? {
        return Err(fail("The original paid-mana counter changed"));
    }
    frame(host, item)?;
    if target_ref.is_none() {
        return Ok(py.None().into_bound(py));
    }
    let context = item.getattr("context")?;
    let snapshot = get(
        &get(&context, "target_snapshots")?,
        &target_ref.extract::<String>()?,
    )?;
    if !get(&context, "targets_revalidated")?.is(&PyBool::new(py, true))
        || !item.getattr("targets")?.contains(target_ref)?
        || !map(&snapshot)?
        || !truth(&call(
            py,
            "quorune.selection.target_query",
            "target_identity_matches_snapshot",
            (host, target_ref, &snapshot),
            None,
        )?)?
    {
        return Err(fail(
            "The paid-mana counter lost its original legal stack target",
        ));
    }
    let stack = host.getattr("state")?.getattr("stack")?;
    let mut selected = None;
    for row in stack.try_iter()? {
        let row = row?;
        if row.getattr("ref")?.eq(target_ref)? {
            selected = Some(row);
            break;
        }
    }
    let selected = selected.ok_or_else(|| fail("The original spell is no longer on the stack"))?;
    let stack_id = selected.getattr("stack_id")?;
    if !stack_id.is_exact_instance_of::<PyString>()
        || !truth(&stack_id)?
        || !get(&snapshot, "stack_id")?.eq(&stack_id)?
    {
        return Err(fail(
            "The paid-mana counter requires an exact original stack incarnation",
        ));
    }
    let kind = selected.getattr("kind")?;
    let paid = if kind.eq("spell_copy")? {
        0i64.into_pyobject(py)?.into_any()
    } else if kind.eq("spell")? {
        let card_id = selected.getattr("card_object_id")?;
        let card = host.getattr("state")?.getattr("cards")?.get_item(card_id)?;
        let facts = selected.getattr("mana_spent_counts")?;
        if facts.is_none()
            || !facts.is_instance(&attr(
                py,
                "quorune.spell_mana_counts",
                "SpellManaSpentCounts",
            )?)?
        {
            return Err(fail("The original spell lacks exact mana-spent facts"));
        }
        facts.call_method1("total_for", (card,))?
    } else {
        return Err(fail("The target is not a spell"));
    };
    if !paid.get_type().is(&py.get_type::<PyInt>()) || paid.lt(0)? {
        return Err(fail("The paid mana amount is invalid"));
    }
    let receipt = fields!(py,"schema_version"=>1,"source_stack"=>item.getattr("ref")?,"target_stack"=>target_ref,
        "target_stack_id"=>stack_id,"paid_mana"=>&paid,"controller"=>item.getattr("controller")?);
    if context.contains(RECEIPT)? {
        if !same(&get(&context, RECEIPT)?, receipt.as_any())? {
            return Err(fail("The target payment receipt changed"));
        }
    } else {
        context.set_item(RECEIPT, receipt)?;
    }
    Ok(
        fields!(py,"op"=>OP,"schema_version"=>INITIAL,"stack"=>target_ref,"paid_mana"=>paid)
            .into_any(),
    )
}
fn prepare<'py>(bound: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = bound.py();
    let actor = context.getattr("actor")?;
    if !map(bound)?
        || !exact_fields(bound, &["op", "schema_version", "stack", "paid_mana"])?
        || !get(bound, "op")?.eq(OP)?
        || !exact_int(&get(bound, "schema_version")?, INITIAL)?
        || !actor.eq(context.getattr("stack_controller")?)?
        || get(bound, "stack")?.eq(context.getattr("stack_ref")?)?
    {
        return Err(fail("The paid-mana counter lost its bound target"));
    }
    let paid = get(bound, "paid_mana")?;
    if !paid.get_type().is(&py.get_type::<PyInt>()) || paid.lt(0)? {
        return Err(fail("The bound paid amount is malformed"));
    }
    let counter = fields!(py,"op"=>"counter_stack_target","stack"=>get(bound,"stack")?);
    let after = fields!(py,"op"=>OP,"schema_version"=>AFTER,"paid_mana"=>paid);
    let children = tuple(py, &[frozen(counter.as_any())?, frozen(after.as_any())?])?;
    let automatic = call(
        py,
        "quorune.semantic_choices.model",
        "AutoContinue",
        ("Counter first, then check the current Wizard condition",),
        Some(&fields!(py,"prepend_effects"=>children)),
    )?;
    call(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoicePreparation",
        (),
        Some(&fields!(py,
        "request"=>py.None(),"continuation_effect"=>frozen(bound)?,"auto_continue"=>automatic)),
    )
}
#[pyfunction]
pub(super) fn next_main_colorless_mana<'py>(
    actor: &Value<'py>,
    amount: &Value<'py>,
    source: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = actor.py();
    if !actor.is_exact_instance_of::<PyString>()
        || !truth(actor)?
        || (!source.is_none() && !source.is_exact_instance_of::<PyString>())
        || !amount.is_exact_instance_of::<PyInt>()
        || amount.lt(0)?
    {
        return Err(fail(
            "Delayed stack mana requires the original resolving role and exact amount",
        ));
    }
    let dynamic = PyList::empty(py);
    if amount.gt(0)? {
        dynamic.append(fields!(py, "op" => "mana", "player" => "$controller",
            "color" => "C", "amount" => amount, "source" => "$source"))?;
    }
    let label = "Add mana at the beginning of the main phase";
    Ok(fields!(py, "op" => "delayed_trigger", "controller" => actor, "source" => source,
        "label" => label, "event" => "step.begin",
        "condition" => fields!(py, "player" => "controller", "step" => "main",
            "phase" => vec!["precombat_main", "postcombat_main"]),
        "once" => true,
        "stack" => fields!(py, "label" => label, "context" => fields!(py, "dynamic_effects" => dynamic)),
    ).into_any())
}

fn schedule<'py>(host: &Value<'py>, item: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    if !map(raw)?
        || !exact_fields(raw, &["op", "schema_version", "paid_mana"])?
        || !get(raw, "op")?.eq(OP)?
        || !exact_int(&get(raw, "schema_version")?, AFTER)?
    {
        return Err(fail("The delayed paid-mana instruction changed"));
    }
    frame(host, item)?;
    let receipt = canonical_receipt(item)?;
    let paid = get(raw, "paid_mana")?;
    if !paid.get_type().is(&py.get_type::<PyInt>())
        || paid.lt(0)?
        || !paid.eq(get(&receipt, "paid_mana")?)?
    {
        return Err(fail(
            "The delayed mana differs from the original payment receipt",
        ));
    }
    let actor = item.getattr("controller")?;
    let query = call(
        py,
        "quorune.object_predicate",
        "ObjectQuerySpec",
        (),
        Some(&fields!(py,"zones"=>("battlefield",),
        "controller"=>&actor,"subtypes_all"=>("wizard",))),
    )?;
    let wizards = call(
        py,
        "quorune.continuous_effect_state",
        "matching_battlefield_objects",
        (host, query),
        None,
    )?;
    if !truth(&wizards)? {
        return Ok(py.None().into_bound(py));
    }
    let source_id = item.getattr("card_object_id")?;
    let source = if source_id.is_none() {
        py.None().into_bound(py)
    } else {
        let card = host
            .getattr("state")?
            .getattr("cards")?
            .call_method1("get", (&source_id,))?;
        if !card.is_none() && card.getattr("zone")?.eq("stack")? {
            card.getattr("ref")?
        } else {
            py.None().into_bound(py)
        }
    };
    next_main_colorless_mana(&actor, &paid, &source)
}
#[pyclass(frozen)]
pub struct CounterPaidWizard;
#[pymethods]
impl CounterPaidWizard {
    #[staticmethod]
    fn marks(value: &Bound<'_, PyAny>) -> PyResult<bool> {
        Ok(map(value)?
            && get(value, "op")?.eq(OP)?
            && (exact_int(&get(value, "schema_version")?, INITIAL)?
                || exact_int(&get(value, "schema_version")?, AFTER)?))
    }
    #[staticmethod]
    fn compile<'py>(py: Python<'py>, text: &str) -> PyResult<Bound<'py, PyAny>> {
        compile(py, text)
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
        target: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        bind(host, item, raw, target)
    }
    #[staticmethod]
    fn prepare<'py>(
        bound: &Bound<'py, PyAny>,
        context: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        prepare(bound, context)
    }
}
