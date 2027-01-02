//! One pre-placement snapshot for heterogeneous +1/+1 counter requests.
//!
//! The caller must authenticate the resolving stack item and exact instruction
//! before using this planner. All amounts are read before any transaction starts.

use np_python_bridge::python_scalar_bridge::{
    Value, call, exact_fields, exact_int, fields, get, map, string, truth, tuple,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyString};
use std::collections::HashSet;

const OP: &str = "place_controller_power_above_base_counters";
const MECHANIC: &str = "controller-power-above-base-counters";
const CAPABILITY: &str = "counter.producer.controller_power_above_base";
const TEMPLATE: &str = "source-attack-controller-power-above-base-counters-v1";

fn instruction(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py, "op" => OP, "schema_version" => 1).into_any())
}

fn exact_instruction(effect: &Value<'_>) -> PyResult<bool> {
    Ok(map(effect)?
        && exact_fields(effect, &["op", "schema_version"])?
        && get(effect, "op")?.eq(OP)?
        && exact_int(&get(effect, "schema_version")?, 1)?)
}

fn capabilities(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(
        py,
        &[
            string(py, CAPABILITY),
            string(py, "counter.producer.fixed_effect"),
            string(py, "counter.placement.quantity_replacement"),
            string(py, "trigger.event.normalized_public_action"),
            string(py, "trigger.placement.apnap"),
        ],
    )
}

fn source_attack(event: &Value<'_>, condition: &Value<'_>) -> PyResult<bool> {
    let py = event.py();
    if !event.eq("creature.attacks")? || !map(condition)? {
        return Ok(false);
    }
    let value = call(
        py,
        "quorune.replacement.immutable",
        "thaw_value",
        (condition,),
        None,
    )?;
    let reference = fields!(py, "field" => "card", "op" => "eq", "value" => "$source.ref");
    let identity = fields!(py, "field" => "card_object_identity", "op" => "eq", "value" => "$source.logical_object_id");
    Ok(value.eq(reference)? || value.eq(identity)?)
}

fn compile<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    if !binding.getattr("active_zone")?.eq("battlefield")?
        || !binding.getattr("variant")?.eq("source_attacks")?
        || !binding.getattr("body")?.eq(body)?
        || !source_attack(
            &binding.getattr("event")?.getattr("value")?,
            &binding.getattr("event_condition")?,
        )?
    {
        return Ok(py.None().into_bound(py));
    }
    let normalized = string(py, " ")
        .call_method1("join", (body.call_method0("split")?,))?
        .call_method1("replace", ("’", "'"))?
        .call_method0("casefold")?;
    if !normalized.eq("for each creature you control with power greater than that creature's base power, put a number of +1/+1 counters on that creature equal to the difference.")? {
        return Ok(py.None().into_bound(py));
    }
    let result = tuple(
        py,
        &[
            string(py, TEMPLATE),
            tuple(py, &[instruction(py)?])?,
            py.None().into_bound(py),
            tuple(py, &[string(py, MECHANIC)])?,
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
        || !exact_instruction(&effects.get_item(0)?)?
    {
        return tuple(py, &[]);
    }
    capabilities(py)
}

fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let caps = program.getattr("capability_dependencies")?;
    let mut marked = false;
    for effect in effects.try_iter()? {
        let effect = effect?;
        if map(&effect)? && get(&effect, "op")?.eq(OP)? {
            marked = true;
        }
    }
    if !marked && !caps.contains(CAPABILITY)? {
        return tuple(py, &[]);
    }
    if effects.len()? != 1
        || !exact_instruction(&effects.get_item(0)?)?
        || !source_attack(
            &program.getattr("event")?,
            &program.getattr("event_condition")?,
        )?
        || !program.getattr("active_zone")?.eq("battlefield")?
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
            "The counter batch requires its original untargeted source attack",
        ));
    }
    capabilities(py)
}

fn plan<'py>(host: &Value<'py>, actor: &Value<'py>, source: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    if !actor.get_type().is(&py.get_type::<PyString>())
        || !truth(actor)?
        || !host.getattr("active_seats")?.contains(actor)?
        || !source.get_type().is(&py.get_type::<PyString>())
        || !truth(source)?
    {
        return Err(PyValueError::new_err(
            "The counter batch needs an active controller and original source",
        ));
    }
    let query_args = fields!(py, "zones" => ("battlefield",), "controller" => actor,
                             "types_all" => ("creature",));
    let query = call(
        py,
        "quorune.object_predicate",
        "ObjectQuerySpec",
        (),
        Some(&query_args),
    )?;
    let cards = call(
        py,
        "quorune.continuous_effect_state",
        "matching_battlefield_objects",
        (host, query),
        None,
    )?;
    let mut snapshot: Vec<(String, Value<'py>, i64)> = Vec::new();
    for card in cards.try_iter()? {
        let card = card?;
        let kwargs = fields!(py, "include_base_power" => true);
        let data = host.call_method("_effective_card_data", (&card,), Some(&kwargs))?;
        let power = call(
            py,
            "quorune.object_query",
            "exact_numeric_characteristic",
            (&card, &data, "power"),
            None,
        )?;
        let base = get(&data, "base_power")?;
        if !power.get_type().is(&py.get_type::<PyInt>())
            || !base.get_type().is(&py.get_type::<PyInt>())
        {
            return Err(PyValueError::new_err(
                "Each affected creature needs exact current and base power",
            ));
        }
        let delta = power
            .extract::<i64>()?
            .checked_sub(base.extract::<i64>()?)
            .ok_or_else(|| {
                PyValueError::new_err("Power difference exceeds the supported integer range")
            })?;
        if delta > 0 {
            let logical = card.getattr("logical_object_id")?.extract::<String>()?;
            if logical.is_empty() {
                return Err(PyValueError::new_err(
                    "A counter recipient needs its current incarnation",
                ));
            }
            snapshot.push((logical, card.getattr("object_id")?, delta));
        }
    }
    snapshot.sort_by(|left, right| left.0.cmp(&right.0));
    if snapshot.windows(2).any(|pair| pair[0].0 == pair[1].0) {
        return Err(PyValueError::new_err(
            "Counter recipients must have distinct incarnations",
        ));
    }
    let mut requests = Vec::with_capacity(snapshot.len());
    for (_, object_id, amount) in snapshot {
        let kwargs = fields!(py, "subject_kind" => "permanent", "subject_id" => object_id,
                             "counter_name" => "+1/+1", "amount" => amount,
                             "placing_player" => actor, "source_ref" => source);
        requests.push(call(
            py,
            "quorune.counter_placement",
            "CounterPlacementRequest",
            (),
            Some(&kwargs),
        )?);
    }
    tuple(py, &requests)
}

fn snapshot<'py>(host: &Value<'py>, actor: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let fail =
        || PyValueError::new_err("Power counters require their original trusted resolving attack");
    if item.is_none() {
        return Err(fail());
    }
    let kind = item.getattr("kind")?;
    if !item.getattr("controller")?.eq(actor)?
        || !get(&item.getattr("context")?, "currently_resolving")?.is(&PyBool::new(py, true))
        || !(kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
        || truth(&item.getattr("targets")?)?
        || !host
            .getattr("state")?
            .getattr("stack")?
            .get_item(-1)?
            .is(item)
    {
        return Err(fail());
    }
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if program.is_none()
        || !truth(&runtime(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
    {
        return Err(fail());
    }
    let requests = plan(host, actor, &item.getattr("ref")?)?;
    let state = host.getattr("state")?;
    let cards = state.getattr("cards")?;
    let mut rows = Vec::new();
    for request in requests.try_iter()? {
        let request = request?;
        let card = cards.get_item(request.getattr("subject_id")?)?;
        rows.push(fields!(py, "ref" => card.getattr("ref")?,
            "identity" => card.getattr("logical_object_id")?, "amount" => request.getattr("amount")?).into_any());
    }
    tuple(py, &rows)
}

fn validate_shares<'py>(
    shares: &Value<'py>,
    refs: &Value<'py>,
    counter: &Value<'py>,
    amount: &Value<'py>,
    maximum: &Value<'py>,
    version: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = shares.py();
    let fail =
        || PyValueError::new_err("Power counter shares require their exact positive snapshot");
    if !exact_int(version, 2)?
        || !counter.eq("+1/+1")?
        || !exact_int(amount, 1)?
        || !maximum.get_type().is(&py.get_type::<PyInt>())
        || !map(shares)?
        || shares.len()? != refs.len()?
        || shares.len()? != maximum.extract::<usize>()?
    {
        return Err(fail());
    }
    let mut seen = HashSet::new();
    for entry in refs.try_iter()? {
        let reference = entry?;
        if !reference.get_type().is(&py.get_type::<PyString>())
            || !truth(&reference)?
            || !shares.contains(&reference)?
        {
            return Err(fail());
        }
        if !seen.insert(reference.extract::<String>()?) {
            return Err(fail());
        }
        let value = shares.get_item(&reference)?;
        if !value.get_type().is(&py.get_type::<PyInt>()) || value.extract::<i64>()? <= 0 {
            return Err(fail());
        }
    }
    call(
        py,
        "quorune.replacement.immutable",
        "FrozenMap",
        (shares,),
        None,
    )
}

fn prepare<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let fail = || PyValueError::new_err("Power counters lost their sealed resolving snapshot");
    let actor = context.getattr("actor")?;
    let query = context.getattr("query")?;
    if !exact_instruction(effect)?
        || !actor.eq(context.getattr("stack_controller")?)?
        || !query.getattr("active_seats")?.contains(&actor)?
    {
        return Err(fail());
    }
    let rows = get(&query.getattr("resolution_condition_facts")?, MECHANIC)?;
    if rows.is_none() {
        return Err(fail());
    }
    let shares = PyDict::new(py);
    let mut refs = Vec::new();
    for row in rows.try_iter()? {
        let row = row?;
        if !map(&row)? || !exact_fields(&row, &["ref", "identity", "amount"])? {
            return Err(fail());
        }
        let reference = get(&row, "ref")?;
        let identity = get(&row, "identity")?;
        let amount = get(&row, "amount")?;
        let object = query.call_method1("object", (&reference,))?;
        if object.is_none()
            || !object.getattr("zone")?.eq("battlefield")?
            || !object.getattr("controller")?.eq(&actor)?
            || !object.getattr("logical_object_id")?.eq(&identity)?
            || truth(&object.getattr("phased_out")?)?
            || !object.getattr("types")?.contains("creature")?
            || !amount.get_type().is(&py.get_type::<PyInt>())
            || amount.extract::<i64>()? <= 0
            || shares.contains(&reference)?
        {
            return Err(fail());
        }
        shares.set_item(&reference, amount)?;
        refs.push(reference);
    }
    let mut intents = Vec::new();
    if !refs.is_empty() {
        let kwargs = fields!(py, "actor" => &actor, "object_refs" => tuple(py, &refs)?,
            "maximum_targets" => refs.len(), "counter_name" => "+1/+1", "amount" => 1,
            "reason" => "Put counters on each creature above its base power",
            "source_ref" => context.getattr("stack_ref")?, "target_shares" => &shares,
            "resolution_allocation_version" => 2);
        intents.push(call(
            py,
            "quorune.semantic_runtime.intents",
            "PlaceCountersOnTargetsIntent",
            (),
            Some(&kwargs),
        )?);
    }
    let automatic = call(
        py,
        "quorune.semantic_choices.model",
        "AutoContinue",
        ("Place the simultaneous power counters",),
        None,
    )?;
    let frozen = call(
        py,
        "quorune.replacement.immutable",
        "FrozenMap",
        (effect,),
        None,
    )?;
    let kwargs = fields!(py, "request" => py.None(), "continuation_effect" => frozen,
        "preparation_intents" => tuple(py, &intents)?, "auto_continue" => automatic);
    call(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoicePreparation",
        (),
        Some(&kwargs),
    )
}

#[pyclass(frozen)]
pub struct CurrentBasePowerCounters;

#[pymethods]
impl CurrentBasePowerCounters {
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
    fn snapshot<'py>(
        host: &Bound<'py, PyAny>,
        actor: &Bound<'py, PyAny>,
        item: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        snapshot(host, actor, item)
    }

    #[staticmethod]
    fn shares<'py>(
        shares: &Bound<'py, PyAny>,
        refs: &Bound<'py, PyAny>,
        counter: &Bound<'py, PyAny>,
        amount: &Bound<'py, PyAny>,
        maximum: &Bound<'py, PyAny>,
        version: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        validate_shares(shares, refs, counter, amount, maximum, version)
    }

    #[staticmethod]
    fn prepare<'py>(
        effect: &Bound<'py, PyAny>,
        context: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        prepare(effect, context)
    }

    #[staticmethod]
    fn plan<'py>(
        host: &Bound<'py, PyAny>,
        actor: &Bound<'py, PyAny>,
        source: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        plan(host, actor, source)
    }
}
