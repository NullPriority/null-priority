//! Countered death occurrence and private own-zone land result.
use np_python_bridge::python_scalar_bridge::{
    Value, call, exact_fields, exact_int, fields, get, map, string, truth, tuple,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PyString};

const CAP: &str = "zone.battlefield.countered_death_optional_land_entry";
const MECHANIC: &str = "countered-death-optional-land-entry";
const OP: &str = "choose_countered_death_land";
const TEMPLATE: &str = "countered-death-optional-own-land-entry-v1";

fn condition(py: Python<'_>) -> PyResult<Value<'_>> {
    let terms = [
        fields!(py, "field" => "types", "op" => "contains_any", "value" => vec!["creature"])
            .into_any(),
        fields!(py, "field" => "counter_names", "op" => "contains_any", "value" => vec!["-1/-1"])
            .into_any(),
    ];
    Ok(fields!(py, "all" => tuple(py, &terms)?).into_any())
}
fn instruction(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py, "op" => OP, "schema_version" => 1, "player" => "$controller").into_any())
}
fn same(value: &Value<'_>, expected: &Value<'_>) -> PyResult<bool> {
    if !map(value)? || !map(expected)? {
        return Ok(false);
    }
    let py = value.py();
    Ok(call(
        py,
        "quorune.replacement.immutable",
        "FrozenMap",
        (value,),
        None,
    )?
    .eq(call(
        py,
        "quorune.replacement.immutable",
        "FrozenMap",
        (expected,),
        None,
    )?)?)
}
fn exact_effect(effect: &Value<'_>) -> PyResult<bool> {
    Ok(map(effect)?
        && exact_fields(effect, &["op", "schema_version", "player"])?
        && exact_int(&get(effect, "schema_version")?, 1)?
        && same(effect, &instruction(effect.py())?)?)
}
fn capabilities(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(
        py,
        &[
            string(py, CAP),
            string(py, "trigger.event.normalized_zone_change"),
            string(py, "trigger.event.qualified_zone_change"),
            string(py, "trigger.event.counter_qualified_zone_change"),
            string(py, "trigger.placement.apnap"),
            string(py, "zone.change.destination_replacement"),
        ],
    )
}
fn compiled<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let text = string(py, " ")
        .call_method1("join", (body.call_method0("split")?,))?
        .call_method0("casefold")?;
    if !text
        .eq("you may put a land card from your hand or graveyard onto the battlefield tapped.")?
        || !binding.getattr("body")?.eq(body)?
        || !binding
            .getattr("event")?
            .getattr("value")?
            .eq("creature.dies")?
        || !binding.getattr("active_zone")?.eq("battlefield")?
        || !same(&binding.getattr("event_condition")?, &condition(py)?)?
    {
        return Ok(py.None().into_bound(py));
    }
    let value = tuple(
        py,
        &[
            string(py, TEMPLATE),
            tuple(py, &[instruction(py)?])?,
            py.None().into_bound(py),
            tuple(py, &[string(py, MECHANIC)])?,
        ],
    )?;
    tuple(py, &[value, PyBool::new(py, true).as_any().clone()])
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
    capabilities(py)
}
fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let mut marked = false;
    for row in effects.try_iter()? {
        let row = row?;
        if map(&row)? && get(&row, "op")?.eq(OP)? {
            marked = true;
        }
    }
    if !marked && !program.getattr("capability_dependencies")?.contains(CAP)? {
        return tuple(py, &[]);
    }
    if effects.len()? != 1
        || !exact_effect(&effects.get_item(0)?)?
        || !program.getattr("event")?.eq("creature.dies")?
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
            "Land entry requires its original countered creature death",
        ));
    }
    capabilities(py)
}
fn snapshot<'py>(host: &Value<'py>, actor: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let fail = || PyValueError::new_err("Land entry lost its original countered-death trigger");
    if item.is_none() {
        return Err(fail());
    }
    let ctx = item.getattr("context")?;
    let kind = item.getattr("kind")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if program.is_none()
        || !truth(&runtime(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !item.getattr("controller")?.eq(actor)?
        || !get(&ctx, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&ctx, "event")?.eq("creature.dies")?
        || !get(&ctx, "counter_names")?.contains("-1/-1")?
        || !(kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
        || truth(&item.getattr("targets")?)?
        || !host
            .getattr("state")?
            .getattr("stack")?
            .get_item(-1)?
            .is(item)
        || !host.getattr("active_seats")?.contains(actor)?
    {
        return Err(fail());
    }
    let state = host.getattr("state")?;
    let cards = state.getattr("cards")?;
    let player = state.getattr("players")?.get_item(actor)?;
    let zones = player.getattr("zones")?;
    let mut rows: Vec<(String, Value<'py>)> = Vec::new();
    for zone in ["hand", "graveyard"] {
        for id in zones.get_item(zone)?.try_iter()? {
            let id = id?;
            let card = cards.get_item(&id)?;
            if !card.getattr("owner")?.eq(actor)?
                || !card.getattr("zone")?.eq(zone)?
                || !truth(&card.getattr("is_card_object")?)?
                || truth(&card.getattr("face_down")?)?
            {
                continue;
            }
            let data = host.call_method1("_effective_card_data", (&card,))?;
            let line = get(&data, "type_line")?;
            if !host
                .call_method1("_type_parts", (line,))?
                .get_item(0)?
                .contains("land")?
            {
                continue;
            }
            let identity = card.getattr("logical_object_id")?;
            let key = identity.extract::<String>()?;
            if key.is_empty() {
                return Err(fail());
            }
            let record = fields!(py, "ref" => card.getattr("ref")?, "identity" => &identity,
                "object_id" => id, "zone" => zone, "zone_change_counter" => card.getattr("zone_change_counter")?);
            rows.push((key, record.into_any()));
        }
    }
    rows.sort_by(|a, b| a.0.cmp(&b.0));
    if rows.windows(2).any(|pair| pair[0].0 == pair[1].0) {
        return Err(fail());
    }
    tuple(
        py,
        &rows.into_iter().map(|(_, row)| row).collect::<Vec<_>>(),
    )
}
fn prepare<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let fail = || PyValueError::new_err("Land entry requires its original private choice frame");
    let actor = context.getattr("actor")?;
    let query = context.getattr("query")?;
    if !map(effect)?
        || !exact_fields(effect, &["op", "schema_version", "player"])?
        || !get(effect, "op")?.eq(OP)?
        || !exact_int(&get(effect, "schema_version")?, 1)?
        || !get(effect, "player")?.eq(&actor)?
        || !actor.eq(context.getattr("stack_controller")?)?
        || !query.getattr("active_seats")?.contains(&actor)?
    {
        return Err(fail());
    }
    let candidates = get(&query.getattr("resolution_condition_facts")?, MECHANIC)?;
    if candidates.is_none() {
        return Err(fail());
    }
    let mut refs = Vec::new();
    let objects = PyList::empty(py);
    for row in candidates.try_iter()? {
        let row = row?;
        if !map(&row)?
            || !exact_fields(
                &row,
                &[
                    "ref",
                    "identity",
                    "object_id",
                    "zone",
                    "zone_change_counter",
                ],
            )?
        {
            return Err(fail());
        }
        let reference = get(&row, "ref")?;
        let current = query.call_method1("object", (&reference,))?;
        if current.is_none()
            || !current.getattr("owner")?.eq(&actor)?
            || !current.getattr("zone")?.eq(get(&row, "zone")?)?
            || !current
                .getattr("logical_object_id")?
                .eq(get(&row, "identity")?)?
            || !truth(&current.getattr("known_to_actor")?)?
            || !current.getattr("types")?.contains("land")?
        {
            return Err(fail());
        }
        objects.append(
            fields!(py, "id" => &reference, "name" => current.getattr("printed_name")?,
            "zone" => current.getattr("zone")?),
        )?;
        refs.push(reference);
    }
    let saved = fields!(py, "op" => OP, "schema_version" => 1, "player" => &actor, "candidates" => &candidates);
    let frozen = call(
        py,
        "quorune.replacement.immutable",
        "FrozenMap",
        (saved,),
        None,
    )?;
    if refs.is_empty() {
        let auto = call(
            py,
            "quorune.semantic_choices.model",
            "AutoContinue",
            ("No eligible land remains",),
            None,
        )?;
        let kwargs = fields!(py, "request" => py.None(), "continuation_effect" => frozen, "auto_continue" => auto);
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoicePreparation",
            (),
            Some(&kwargs),
        );
    }
    let choice_args = fields!(py, "field_name" => "card", "legal_refs" => tuple(py, &refs)?,
        "zones" => ("hand", "graveyard"), "minimum" => 0, "maximum" => 1,
        "optional" => true, "owner_relation" => "actor", "visibility" => "actor_private");
    let choice = call(
        py,
        "quorune.semantic_choices.model",
        "ObjectChoice",
        (),
        Some(&choice_args),
    )?;
    let public = fields!(py, "stack" => context.getattr("stack_ref")?, "operation" => OP, "objects" => objects);
    let request_args = fields!(py, "prompt" => "You may put a land card from your hand or graveyard onto the battlefield tapped.",
        "choice" => choice, "public_context" => public);
    let request = call(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoiceRequest",
        (),
        Some(&request_args),
    )?;
    let result = fields!(py, "request" => request, "continuation_effect" => frozen);
    call(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoicePreparation",
        (),
        Some(&result),
    )
}
fn complete<'py>(
    continuation: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = continuation.py();
    let fail = || PyValueError::new_err("Choose an original current owned land or decline");
    let saved = continuation.getattr("effect")?;
    let actor = continuation
        .getattr("semantic_frame")?
        .getattr("controller")?;
    if !map(&saved)?
        || !exact_fields(&saved, &["op", "schema_version", "player", "candidates"])?
        || !get(&saved, "op")?.eq(OP)?
        || !exact_int(&get(&saved, "schema_version")?, 1)?
        || !get(&saved, "player")?.eq(&actor)?
        || !query.getattr("active_seats")?.contains(&actor)?
        || !map(response)?
    {
        return Err(fail());
    }
    for key in response.call_method0("keys")?.try_iter()? {
        let key = key?.extract::<String>()?;
        if ![
            "card",
            "action",
            "action_id",
            "a",
            "cap",
            "reason",
            "plan",
            "next",
            "choice_schema",
            "label",
        ]
        .contains(&key.as_str())
        {
            return Err(fail());
        }
    }
    let selected = get(response, "card")?;
    if selected.is_none() {
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceCompletion",
            (),
            None,
        );
    }
    if !selected.get_type().is(&py.get_type::<PyString>()) || !truth(&selected)? {
        return Err(fail());
    }
    for candidate in get(&saved, "candidates")?.try_iter()? {
        let candidate = candidate?;
        if !map(&candidate)?
            || !exact_fields(
                &candidate,
                &[
                    "ref",
                    "identity",
                    "object_id",
                    "zone",
                    "zone_change_counter",
                ],
            )?
        {
            return Err(fail());
        }
        if !get(&candidate, "ref")?.eq(&selected)? {
            continue;
        }
        let row = query.call_method1("object", (&selected,))?;
        let zone = get(&candidate, "zone")?;
        let counter = get(&candidate, "zone_change_counter")?;
        if row.is_none()
            || !(zone.eq("hand")? || zone.eq("graveyard")?)
            || !row.getattr("zone")?.eq(&zone)?
            || !row.getattr("owner")?.eq(&actor)?
            || !row
                .getattr("logical_object_id")?
                .eq(get(&candidate, "identity")?)?
            || !row
                .getattr("object_id")?
                .eq(get(&candidate, "object_id")?)?
            || !truth(&row.getattr("known_to_actor")?)?
            || !row.getattr("types")?.contains("land")?
            || !counter.get_type().is(&py.get_type::<PyInt>())
        {
            return Err(fail());
        }
        let args = fields!(py, "actor" => &actor, "object_ref" => &selected, "expected_zones" => (zone,),
            "destination" => "battlefield", "reason" => "Put the chosen land onto the battlefield tapped",
            "required_types" => ("land",), "owned_only" => true, "new_controller" => actor,
            "tapped_policy" => "tapped", "optional_if_missing" => true, "expected_zone_change_counter" => counter);
        let intent = call(
            py,
            "quorune.semantic_runtime.zone_move_intent",
            "ZoneMoveIntent",
            (),
            Some(&args),
        )?;
        let kwargs = fields!(py, "intents" => tuple(py, &[intent])?);
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceCompletion",
            (),
            Some(&kwargs),
        );
    }
    Err(fail())
}
#[pyclass(frozen)]
pub struct CounteredDeathLand;
#[pymethods]
impl CounteredDeathLand {
    #[staticmethod]
    fn condition<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        condition(py)
    }
    #[staticmethod]
    fn compile<'py>(
        binding: &Bound<'py, PyAny>,
        body: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        compiled(binding, body)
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
    fn prepare<'py>(
        effect: &Bound<'py, PyAny>,
        context: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        prepare(effect, context)
    }
    #[staticmethod]
    fn complete<'py>(
        continuation: &Bound<'py, PyAny>,
        response: &Bound<'py, PyAny>,
        query: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        complete(continuation, response, query)
    }
}
