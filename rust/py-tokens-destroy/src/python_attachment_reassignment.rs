//! Ordered, optional reassignment of a retained controlled attachment cohort.
use np_python_bridge::python_scalar_bridge::{
    Value, call, exact_fields, exact_int, fields, get, map, string, truth, tuple,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyString};
use std::collections::HashSet;

const CAP: &str = "attachment.action.per_attachment_controlled_creature";
const MECHANIC: &str = "optional-per-attachment-controlled-creature";
const OP: &str = "choose_optional_attachment_reassignment";
const COMMIT: &str = "optional_attachment_reassignment_commit";
const TEMPLATE: &str = "optional-per-controlled-attachment-reassignment-v1";

fn instruction(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py, "op" => OP, "schema_version" => 1, "player" => "$controller").into_any())
}
fn exact_effect(effect: &Value<'_>) -> PyResult<bool> {
    Ok(map(effect)?
        && exact_fields(effect, &["op", "schema_version", "player"])?
        && get(effect, "op")?.eq(OP)?
        && exact_int(&get(effect, "schema_version")?, 1)?
        && get(effect, "player")?.eq("$controller")?)
}
fn caps(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(
        py,
        &[
            string(py, CAP),
            string(py, "attachment.action.fixed_source"),
            string(py, "attachment.aura.typed_restriction"),
            string(py, "attachment.reconfigure.fixed_mana"),
            string(py, "trigger.event.normalized_public_action"),
        ],
    )
}
fn compiled<'py>(body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let text = string(py, " ")
        .call_method1("join", (body.call_method0("split")?,))?
        .call_method0("casefold")?;
    if !text.eq(
        "for each aura and equipment you control, you may attach it to a creature you control.",
    )? {
        return Ok(py.None().into_bound(py));
    }
    tuple(
        py,
        &[
            string(py, TEMPLATE),
            tuple(py, &[instruction(py)?])?,
            py.None().into_bound(py),
            tuple(py, &[string(py, MECHANIC)])?,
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
        || !program.getattr("event")?.eq("resolve")?
        || !program.getattr("active_zone")?.eq("stack")?
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.len()? != 0
        || !program.getattr("trigger_limit")?.is_none()
        || !program.getattr("coverage")?.contains(MECHANIC)?
    {
        return Err(PyValueError::new_err(
            "Attachment reassignment requires the original untargeted resolving spell",
        ));
    }
    caps(py)
}
fn frame<'py>(host: &Value<'py>, actor: &Value<'py>, item: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let fail =
        || PyValueError::new_err("Attachment reassignment lost its original resolving spell");
    if item.is_none() {
        return Err(fail());
    }
    let context = item.getattr("context")?;
    let kind = item.getattr("kind")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if program.is_none()
        || !truth(&runtime(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !item.getattr("controller")?.eq(actor)?
        || !host.getattr("active_seats")?.contains(actor)?
        || !(kind.eq("spell")? || kind.eq("spell_copy")?)
        || truth(&item.getattr("targets")?)?
        || !get(&context, "currently_resolving")?.is(&PyBool::new(py, true))
        || !host
            .getattr("state")?
            .getattr("stack")?
            .get_item(-1)?
            .is(item)
    {
        return Err(fail());
    }
    Ok(())
}
fn snapshot<'py>(host: &Value<'py>, actor: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    frame(host, actor, item)?;
    let py = host.py();
    let state = host.getattr("state")?;
    let cards = state.getattr("cards")?;
    let mut attachments: Vec<(String, Value<'py>)> = Vec::new();
    let mut creatures: Vec<(String, Value<'py>)> = Vec::new();
    for value in cards.call_method0("values")?.try_iter()? {
        let card = value?;
        if !card.getattr("zone")?.eq("battlefield")?
            || !card.getattr("controller")?.eq(actor)?
            || truth(&card.getattr("phased_out")?)?
        {
            continue;
        }
        let data = host.call_method1("_effective_card_data", (&card,))?;
        let types = host.call_method1("_type_parts", (get(&data, "type_line")?,))?;
        let main = types.get_item(0)?;
        let sub = types.get_item(1)?;
        let identity = card.getattr("logical_object_id")?;
        let key = identity.extract::<String>()?;
        if key.is_empty() {
            return Err(PyValueError::new_err(
                "Public attachment cohorts require exact incarnations",
            ));
        }
        let row = fields!(py, "ref" => card.getattr("ref")?, "identity" => identity, "object_id" => card.getattr("object_id")?);
        if main.contains("creature")? {
            creatures.push((key.clone(), row.clone().into_any()));
        }
        if (main.contains("enchantment")? && sub.contains("aura")?)
            || (main.contains("artifact")? && sub.contains("equipment")?)
        {
            attachments.push((key, row.into_any()));
        }
    }
    attachments.sort_by(|a, b| a.0.cmp(&b.0));
    creatures.sort_by(|a, b| a.0.cmp(&b.0));
    if attachments.windows(2).any(|pair| pair[0].0 == pair[1].0)
        || creatures.windows(2).any(|pair| pair[0].0 == pair[1].0)
    {
        return Err(PyValueError::new_err(
            "Public attachment cohort identities must be distinct",
        ));
    }
    let availability = PyDict::new(py);
    for (_, creature) in &creatures {
        let target = get(creature, "ref")?;
        let evaluated = call(
            py,
            "quorune.effect_runtime.controlled_attachment_batch",
            "_eligible_attachments",
            (host, actor, &target),
            None,
        )?;
        let choices = evaluated.get_item(1)?;
        for key in choices.call_method0("keys")?.try_iter()? {
            let key = key?;
            let refs = availability.call_method1("setdefault", (&key, PyList::empty(py)))?;
            refs.call_method1("append", (&target,))?;
        }
    }
    let raw_attachments = tuple(
        py,
        &attachments
            .into_iter()
            .map(|(_, row)| row)
            .collect::<Vec<_>>(),
    )?;
    let raw_creatures = tuple(
        py,
        &creatures
            .into_iter()
            .map(|(_, row)| row)
            .collect::<Vec<_>>(),
    )?;
    Ok(fields!(py, "attachments" => raw_attachments, "creatures" => raw_creatures, "eligible" => &availability).into_any())
}

fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "quorune.replacement.immutable",
        "FrozenMap",
        (value,),
        None,
    )
}
fn step<'py>(
    py: Python<'py>,
    actor: &Value<'py>,
    remaining: &Value<'py>,
    assignments: &Value<'py>,
) -> PyResult<Value<'py>> {
    frozen(
        fields!(py, "op" => OP, "schema_version" => 1, "player" => actor,
        "phase" => "each", "remaining" => remaining, "assignments" => assignments)
        .as_any(),
    )
}
fn prep<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let fail =
        || PyValueError::new_err("Attachment reassignment lost its controlled public cohort");
    let actor = context.getattr("actor")?;
    let query = context.getattr("query")?;
    if !map(effect)?
        || !get(effect, "op")?.eq(OP)?
        || !exact_int(&get(effect, "schema_version")?, 1)?
        || !get(effect, "player")?.eq(&actor)?
        || !actor.eq(context.getattr("stack_controller")?)?
        || !query.getattr("active_seats")?.contains(&actor)?
    {
        return Err(fail());
    }
    let current = get(&query.getattr("resolution_condition_facts")?, MECHANIC)?;
    if !map(&current)? {
        return Err(fail());
    }
    let phase = get(effect, "phase")?;
    let stack = context.getattr("stack_ref")?;
    if phase.is_none() {
        if !exact_fields(effect, &["op", "schema_version", "player"])? {
            return Err(fail());
        }
        let cohort = get(&current, "attachments")?;
        if cohort.len()? == 0 {
            let automatic = call(
                py,
                "quorune.semantic_choices.model",
                "AutoContinue",
                ("No controlled attachments remain",),
                None,
            )?;
            let kwargs = fields!(py,"request"=>py.None(),"continuation_effect"=>frozen(effect)?,"auto_continue"=>automatic);
            return call(
                py,
                "quorune.semantic_choices.model",
                "SemanticChoicePreparation",
                (),
                Some(&kwargs),
            );
        }
        if cohort.len()? == 1 {
            let next = step(py, &actor, &cohort, &tuple(py, &[])?)?;
            let automatic = call(
                py,
                "quorune.semantic_choices.model",
                "AutoContinue",
                ("Choose the attachment destination",),
                Some(&fields!(py,"prepend_effects"=>tuple(py,&[next])?)),
            )?;
            let kwargs = fields!(py,"request"=>py.None(),"continuation_effect"=>frozen(effect)?,"auto_continue"=>automatic);
            return call(
                py,
                "quorune.semantic_choices.model",
                "SemanticChoicePreparation",
                (),
                Some(&kwargs),
            );
        }
        let mut refs = Vec::new();
        let objects = PyList::empty(py);
        for entry in cohort.try_iter()? {
            let row = entry?;
            let reference = get(&row, "ref")?;
            let found = query.call_method1("object", (&reference,))?;
            if found.is_none() {
                return Err(fail());
            }
            objects.append(fields!(py,"id"=>&reference,"name"=>found.getattr("printed_name")?))?;
            refs.push(reference);
        }
        let choice = call(
            py,
            "quorune.semantic_choices.model",
            "OrderingChoice",
            (),
            Some(
                &fields!(py,"field_name"=>"order","legal_refs"=>tuple(py,&refs)?,"complete_permutation"=>true),
            ),
        )?;
        let request = call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceRequest",
            (),
            Some(
                &fields!(py,"prompt"=>"Choose the order to consider your Auras and Equipment.","choice"=>choice,
                "public_context"=>fields!(py,"stack"=>&stack,"operation"=>OP,"objects"=>objects)),
            ),
        )?;
        let saved = fields!(py,"op"=>OP,"schema_version"=>1,"player"=>actor,"phase"=>"order","cohort"=>cohort);
        let args = fields!(py,"request"=>request,"continuation_effect"=>frozen(saved.as_any())?);
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoicePreparation",
            (),
            Some(&args),
        );
    }
    if !phase.eq("each")?
        || !exact_fields(
            effect,
            &[
                "op",
                "schema_version",
                "player",
                "phase",
                "remaining",
                "assignments",
            ],
        )?
    {
        return Err(fail());
    }
    let remaining = get(effect, "remaining")?;
    let assignments = get(effect, "assignments")?;
    let mut seen = HashSet::new();
    for value in remaining.try_iter()? {
        let value = value?;
        if !map(&value)?
            || !exact_fields(&value, &["ref", "identity", "object_id"])?
            || !seen.insert(get(&value, "identity")?.extract::<String>()?)
        {
            return Err(fail());
        }
    }
    if remaining.len()? == 0 {
        let mut pending = Vec::new();
        if truth(&assignments)? {
            pending.push(frozen(
                fields!(py,"op"=>"attach","optional_attachment_reassignment_commit"=>1,
                "stack"=>&stack,"assignments"=>&assignments)
                .as_any(),
            )?);
        }
        let automatic = call(
            py,
            "quorune.semantic_choices.model",
            "AutoContinue",
            ("Apply the simultaneous attachment choices",),
            Some(&fields!(py,"prepend_effects"=>tuple(py,&pending)?)),
        )?;
        let args = fields!(py,"request"=>py.None(),"continuation_effect"=>frozen(effect)?,"auto_continue"=>automatic);
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoicePreparation",
            (),
            Some(&args),
        );
    }
    let first = remaining.get_item(0)?;
    if !map(&first)? || !exact_fields(&first, &["ref", "identity", "object_id"])? {
        return Err(fail());
    }
    let attachment = get(&first, "ref")?;
    let row = query.call_method1("object", (&attachment,))?;
    let eligible_map = get(&current, "eligible")?;
    let possible = if row.is_none()
        || !row
            .getattr("logical_object_id")?
            .eq(get(&first, "identity")?)?
        || !row.getattr("object_id")?.eq(get(&first, "object_id")?)?
        || !row.getattr("controller")?.eq(&actor)?
        || !row.getattr("zone")?.eq("battlefield")?
        || truth(&row.getattr("phased_out")?)?
        || !map(&eligible_map)?
    {
        py.None().into_bound(py)
    } else {
        get(&eligible_map, &attachment.extract::<String>()?)?
    };
    if possible.is_none() || !truth(&possible)? {
        let mut rest = Vec::new();
        for i in 1..remaining.len()? {
            rest.push(remaining.get_item(i)?);
        }
        let next = step(py, &actor, &tuple(py, &rest)?, &assignments)?;
        let automatic = call(
            py,
            "quorune.semantic_choices.model",
            "AutoContinue",
            ("This attachment has no legal destination",),
            Some(&fields!(py,"prepend_effects"=>tuple(py,&[next])?)),
        )?;
        let args = fields!(py,"request"=>py.None(),"continuation_effect"=>frozen(effect)?,"auto_continue"=>automatic);
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoicePreparation",
            (),
            Some(&args),
        );
    }
    let mut target_rows = Vec::new();
    let mut refs = Vec::new();
    let objects = PyList::empty(py);
    for ref_value in possible.try_iter()? {
        let target = ref_value?;
        let view = query.call_method1("object", (&target,))?;
        if view.is_none()
            || !view.getattr("controller")?.eq(&actor)?
            || !view.getattr("types")?.contains("creature")?
        {
            return Err(fail());
        }
        target_rows.push(fields!(py,"ref"=>&target,"identity"=>view.getattr("logical_object_id")?,"object_id"=>view.getattr("object_id")?).into_any());
        objects.append(fields!(py,"id"=>&target,"name"=>view.getattr("printed_name")?))?;
        refs.push(target);
    }
    let choice = call(
        py,
        "quorune.semantic_choices.model",
        "ObjectChoice",
        (),
        Some(&fields!(py,"field_name"=>"card",
        "legal_refs"=>tuple(py,&refs)?,"zones"=>("battlefield",),"minimum"=>0,"maximum"=>1,
        "optional"=>true,"controller_relation"=>"self")),
    )?;
    let request = call(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoiceRequest",
        (),
        Some(
            &fields!(py,"prompt"=>"You may attach this Aura or Equipment to a creature you control.","choice"=>choice,
            "public_context"=>fields!(py,"stack"=>&stack,"operation"=>OP,"attachment"=>&attachment,"objects"=>objects)),
        ),
    )?;
    let saved = fields!(py,"op"=>OP,"schema_version"=>1,"player"=>actor,"phase"=>"destination",
        "remaining"=>remaining,"assignments"=>assignments,"destinations"=>tuple(py,&target_rows)?);
    let args = fields!(py,"request"=>request,"continuation_effect"=>frozen(saved.as_any())?);
    call(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoicePreparation",
        (),
        Some(&args),
    )
}
fn complete<'py>(
    continuation: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = continuation.py();
    let fail = || PyValueError::new_err("The attachment choice changed its original public cohort");
    let saved = continuation.getattr("effect")?;
    let actor = continuation
        .getattr("semantic_frame")?
        .getattr("controller")?;
    let stack = continuation.getattr("stack_ref")?;
    if !map(&saved)?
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
            "order",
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
    let stack_view = query.call_method1("stack_object", (&stack,))?;
    if stack_view.is_none() || !stack_view.getattr("controller")?.eq(&actor)? {
        return Err(fail());
    }
    let phase = get(&saved, "phase")?;
    if phase.eq("order")? {
        if response.contains("card")?
            || !exact_fields(
                &saved,
                &["op", "schema_version", "player", "phase", "cohort"],
            )?
        {
            return Err(fail());
        }
        let cohort = get(&saved, "cohort")?;
        let order = get(response, "order")?;
        if order.is_none() || order.len()? != cohort.len()? {
            return Err(fail());
        }
        let mut seen = HashSet::new();
        let mut arranged = Vec::new();
        for candidate in order.try_iter()? {
            let candidate = candidate?;
            if !candidate.get_type().is(&py.get_type::<PyString>())
                || !truth(&candidate)?
                || !seen.insert(candidate.extract::<String>()?)
            {
                return Err(fail());
            }
            let mut found = None;
            for member in cohort.try_iter()? {
                let member = member?;
                if !map(&member)? || !exact_fields(&member, &["ref", "identity", "object_id"])? {
                    return Err(fail());
                }
                if get(&member, "ref")?.eq(&candidate)? {
                    found = Some(member);
                    break;
                }
            }
            let member = found.ok_or_else(fail)?;
            let row = query.call_method1("object", (&candidate,))?;
            if row.is_none()
                || !row
                    .getattr("logical_object_id")?
                    .eq(get(&member, "identity")?)?
                || !row.getattr("object_id")?.eq(get(&member, "object_id")?)?
                || !row.getattr("controller")?.eq(&actor)?
                || !row.getattr("zone")?.eq("battlefield")?
            {
                return Err(fail());
            }
            arranged.push(member);
        }
        let next = step(py, &actor, &tuple(py, &arranged)?, &tuple(py, &[])?)?;
        let kwargs = fields!(py,"prepend_effects"=>tuple(py,&[next])?);
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceCompletion",
            (),
            Some(&kwargs),
        );
    }
    if response.contains("order")?
        || !phase.eq("destination")?
        || !exact_fields(
            &saved,
            &[
                "op",
                "schema_version",
                "player",
                "phase",
                "remaining",
                "assignments",
                "destinations",
            ],
        )?
    {
        return Err(fail());
    }
    let remaining = get(&saved, "remaining")?;
    if remaining.len()? == 0 {
        return Err(fail());
    }
    let source = remaining.get_item(0)?;
    if !map(&source)? || !exact_fields(&source, &["ref", "identity", "object_id"])? {
        return Err(fail());
    }
    let mut rest = Vec::new();
    for index in 1..remaining.len()? {
        rest.push(remaining.get_item(index)?);
    }
    let previous = get(&saved, "assignments")?;
    let chosen = get(response, "card")?;
    if chosen.is_none() {
        let next = step(py, &actor, &tuple(py, &rest)?, &previous)?;
        return call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceCompletion",
            (),
            Some(&fields!(py,"prepend_effects"=>tuple(py,&[next])?)),
        );
    }
    if !chosen.get_type().is(&py.get_type::<PyString>()) || !truth(&chosen)? {
        return Err(fail());
    }
    let mut retained = None;
    for value in get(&saved, "destinations")?.try_iter()? {
        let row = value?;
        if !map(&row)? || !exact_fields(&row, &["ref", "identity", "object_id"])? {
            return Err(fail());
        }
        if get(&row, "ref")?.eq(&chosen)? {
            retained = Some(row);
            break;
        }
    }
    let target = retained.ok_or_else(fail)?;
    let target_view = query.call_method1("object", (&chosen,))?;
    let source_ref = get(&source, "ref")?;
    let source_view = query.call_method1("object", (&source_ref,))?;
    let current = get(&query.getattr("resolution_condition_facts")?, MECHANIC)?;
    let eligible = get(
        &get(&current, "eligible")?,
        &source_ref.extract::<String>()?,
    )?;
    if source_view.is_none()
        || target_view.is_none()
        || eligible.is_none()
        || !eligible.contains(&chosen)?
        || !source_view
            .getattr("logical_object_id")?
            .eq(get(&source, "identity")?)?
        || !source_view
            .getattr("object_id")?
            .eq(get(&source, "object_id")?)?
        || !target_view
            .getattr("logical_object_id")?
            .eq(get(&target, "identity")?)?
        || !target_view
            .getattr("object_id")?
            .eq(get(&target, "object_id")?)?
        || !source_view.getattr("controller")?.eq(&actor)?
        || !target_view.getattr("controller")?.eq(&actor)?
    {
        return Err(fail());
    }
    let mut assignments = Vec::new();
    for value in previous.try_iter()? {
        assignments.push(value?);
    }
    assignments.push(
        fields!(py,"source"=>source_ref,"source_identity"=>get(&source,"identity")?,
        "target"=>chosen,"target_identity"=>get(&target,"identity")?)
        .into_any(),
    );
    let next = step(py, &actor, &tuple(py, &rest)?, &tuple(py, &assignments)?)?;
    let kwargs = fields!(py,"prepend_effects"=>tuple(py,&[next])?);
    call(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoiceCompletion",
        (),
        Some(&kwargs),
    )
}

fn commit<'py>(
    host: &Value<'py>,
    effect: &Value<'py>,
    actor: &Value<'py>,
    reason: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let fail = || PyValueError::new_err("The attachment move lost its accepted exact choice");
    if !map(effect)? || !get(effect, "op")?.eq("attach")? || !exact_int(&get(effect, COMMIT)?, 1)? {
        return Err(fail());
    }
    let fields_present = effect.len()?;
    let has_runtime = effect.contains("_runtime_source")?;
    let has_reason = effect.contains("reason")?;
    if fields_present != 4 + (if has_runtime { 1 } else { 0 }) + (if has_reason { 1 } else { 0 }) {
        return Err(fail());
    }
    for name in ["op", COMMIT, "stack", "assignments"] {
        if !effect.contains(name)? {
            return Err(fail());
        }
    }
    let state = host.getattr("state")?;
    let item = state.getattr("stack")?.get_item(-1)?;
    if !item.getattr("ref")?.eq(get(effect, "stack")?)? {
        return Err(fail());
    }
    frame(host, actor, &item)?;
    let mut retained: Vec<(Value<'py>, Value<'py>, Value<'py>, bool)> = Vec::new();
    let mut seen = HashSet::new();
    for value in get(effect, "assignments")?.try_iter()? {
        let assignment = value?;
        if !map(&assignment)?
            || !exact_fields(
                &assignment,
                &["source", "source_identity", "target", "target_identity"],
            )?
        {
            return Err(fail());
        }
        let source_ref = get(&assignment, "source")?;
        let target_ref = get(&assignment, "target")?;
        if !seen.insert(source_ref.extract::<String>()?) {
            return Err(fail());
        }
        let resolved = call(
            py,
            "quorune.effect_runtime.controlled_attachment_batch",
            "_eligible_attachments",
            (host, actor, &target_ref),
            None,
        )?;
        let target = resolved.get_item(0)?;
        let options = resolved.get_item(1)?;
        if target.is_none()
            || !target.getattr("controller")?.eq(actor)?
            || !target
                .getattr("logical_object_id")?
                .eq(get(&assignment, "target_identity")?)?
            || !options.contains(&source_ref)?
        {
            return Err(fail());
        }
        let pair = options.get_item(&source_ref)?;
        let attachment = pair.get_item(0)?;
        if !attachment
            .getattr("logical_object_id")?
            .eq(get(&assignment, "source_identity")?)?
        {
            return Err(fail());
        }
        let kind = pair.get_item(1)?;
        let reconfigure = kind.eq("equipment")?
            && truth(&call(
                py,
                "quorune.rules.reconfigure",
                "source_has_reconfigure",
                (host, &attachment),
                None,
            )?)?;
        retained.push((attachment, target, kind, reconfigure));
    }
    if retained.is_empty() {
        return Err(fail());
    }
    // Capture all detachments before making any move; dispatch only after the
    // complete prevalidated cohort has been attached.
    let mut departures = Vec::new();
    for (attachment, target, _, _) in &retained {
        if !attachment
            .getattr("attached_to")?
            .eq(target.getattr("object_id")?)?
        {
            departures.push(call(
                py,
                "quorune.unattachment_triggers",
                "prepare_equipment_unattachment",
                (host, attachment),
                None,
            )?);
        }
    }
    let mut result = Vec::new();
    for (attachment, target, kind, reconfigure) in &retained {
        result.push(call(
            py,
            "quorune.effect_runtime.controlled_attachment_batch",
            "commit_legal_object_attachment",
            (host, actor, attachment, target, kind, reason),
            Some(&fields!(py,"known_reconfigure"=>*reconfigure)),
        )?);
    }
    for departure in departures {
        call(
            py,
            "quorune.unattachment_triggers",
            "dispatch_unattachment",
            (host, departure),
            None,
        )?;
    }
    tuple(py, &result)
}

#[pyclass(frozen)]
pub struct AttachmentReassignment;
#[pymethods]
impl AttachmentReassignment {
    #[staticmethod]
    fn optional_equipment_set_to_self(text: &str) -> bool {
        let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
        normalized
            .strip_suffix('.')
            .unwrap_or(&normalized)
            .eq_ignore_ascii_case("You may attach any number of target Equipment to it")
    }

    #[staticmethod]
    fn fixed_mixed_mana_life_equip_price(text: &str) -> Option<&'static str> {
        let text = text.strip_suffix('.').unwrap_or(text);
        (text.eq_ignore_ascii_case("Equip—{2}, Pay 2 life")
            || text.eq_ignore_ascii_case("Equip-{2}, Pay 2 life"))
        .then_some("{2}, Pay 2 life")
    }

    #[staticmethod]
    fn compile<'py>(body: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        compiled(body)
    }
    #[staticmethod]
    fn attached_face_up_prohibition_text(text: &str) -> bool {
        let material = text
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .replace('’', "'");
        material.eq_ignore_ascii_case(
            "As long as enchanted creature is face down, it can't be turned face up.",
        )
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
        prep(effect, context)
    }
    #[staticmethod]
    fn complete<'py>(
        continuation: &Bound<'py, PyAny>,
        response: &Bound<'py, PyAny>,
        query: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        complete(continuation, response, query)
    }
    #[staticmethod]
    fn commit<'py>(
        host: &Bound<'py, PyAny>,
        effect: &Bound<'py, PyAny>,
        actor: &Bound<'py, PyAny>,
        reason: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        commit(host, effect, actor, reason)
    }
}
