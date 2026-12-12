//! Owned graveyard attachment targets and one replacement-aware attached entry group.

use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PySet};

const FIELD: &str = "graveyard_attachment_entry";
const OP: &str = "reanimate_targets";
const VERSION: i64 = 68;
const CAP: &str = "zone.reanimate.attached_owned_graveyard_set";
const MECHANIC: &str = "source-aura-graveyard-attached-return-set";
const OWNER: &str = "quorune.rules.graveyard_attached_return";
const ATTACHMENT: &str = "quorune.attachment_references";
const HOST: &str = "quorune.semantic_runtime.fixed_target_set_handlers";
const SINK: &str = "quorune.effect_runtime.controlled_attachment_batch";

fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn rule(py: Python<'_>, message: &str) -> PyErr {
    match call(py, "quorune.errors", "GameRuleError", (message,), None) {
        Ok(value) => PyErr::from_value(value),
        Err(failure) => failure,
    }
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "quorune.replacement.immutable",
        "thaw_value",
        (value,),
        None,
    )
}
fn exact_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value
        .get_type()
        .is(&value.py().get_type::<pyo3::types::PyString>())
        && truth(value)?)
}
fn cards<'py>(host: &Value<'py>) -> PyResult<Value<'py>> {
    host.getattr("state")?.getattr("cards")
}
fn lookup<'py>(mapping: &Value<'py>, key: &Value<'py>) -> PyResult<Value<'py>> {
    mapping.call_method1("get", (key,))
}
fn selected_count(py: Python<'_>) -> PyResult<Value<'_>> {
    call(
        py,
        "quorune.target_cardinality",
        "selected_target_count_descriptor",
        (),
        None,
    )
}

fn raw_tag(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    Ok(fields!(py,"schema_version"=>1))
}
fn target(py: Python<'_>) -> PyResult<Value<'_>> {
    let count = fields!(py,"schema_version"=>2,"selection"=>"up_to","parameter"=>"any_number");
    let found = fields!(py,"zones"=>PyList::new(py,["graveyard"])?,"categories"=>PyList::new(py,["card"])?,
        "owner_relation"=>"you","subtypes_any"=>PyList::new(py,["aura","equipment"])?,"count_parameter"=>count);
    found.set_item(FIELD, raw_tag(py)?)?;
    Ok(found.into_any())
}
fn relation(py: Python<'_>) -> PyResult<Value<'_>> {
    let enchant = attr(py, ATTACHMENT, "AttachmentReferenceKind")?.getattr("ENCHANTED")?;
    call(
        py,
        ATTACHMENT,
        "AttachmentReferenceSpec",
        (enchant, "permanent"),
        Some(&fields!(py,"schema_version"=>2)),
    )
}
fn action(py: Python<'_>) -> PyResult<Value<'_>> {
    let result = fields!(py,"op"=>OP,"schema_version"=>VERSION,"announced_target_count"=>true,"cards"=>"$targets",
        "maximum_targets"=>selected_count(py)?,"battlefield_controller"=>"actor","battlefield_tapped"=>false,
        "recipient"=>relation(py)?.call_method0("to_dict")?);
    result.set_item(FIELD, raw_tag(py)?)?;
    Ok(result.into_any())
}
fn caps(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(
        py,
        &[
            CAP,
            "attachment.reference.current_or_lki",
            "object.reference.source_attachment_information",
            "attachment.aura.typed_restriction",
            "attachment.action.fixed_source",
            "target.cardinality.any_number",
            "resolution.effect.fixed_homogeneous_target_set",
            "zone.reanimate.fixed_target_set",
            "zone.reanimate.fixed_target",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        ]
        .into_iter()
        .map(|cap| string(py, cap))
        .collect::<Vec<_>>(),
    )
}
fn marks(effect: &Value<'_>) -> PyResult<bool> {
    Ok(map(effect)?
        && (effect.contains(FIELD)?
            || (get(effect, "op")?.eq(OP)? && get(effect, "schema_version")?.eq(VERSION)?)))
}
fn node<'py>(effects: &Value<'py>, schema: &Value<'py>, mech: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 1 || !mech.contains(MECHANIC)? || !thaw(schema)?.eq(target(py)?)? {
        return tuple(py, &[]);
    }
    let actual = effects.get_item(0)?;
    let descriptor = get(&actual, FIELD)?;
    if !map(&descriptor)?
        || !exact_int(&get(&descriptor, "schema_version")?, 1)?
        || !exact_int(&get(&actual, "schema_version")?, VERSION)?
        || !thaw(&actual)?.eq(action(py)?)?
    {
        return tuple(py, &[]);
    }
    caps(py)
}

fn source_event(event: &Value<'_>, condition: &Value<'_>) -> PyResult<bool> {
    let py = event.py();
    let current = fields!(py,"field"=>"card","op"=>"eq","value"=>"$source.ref");
    let source =
        fields!(py,"field"=>"card_object_identity","op"=>"eq","value"=>"$source.logical_object_id");
    let matching =
        !condition.is_none() && (thaw(condition)?.eq(current)? || thaw(condition)?.eq(source)?);
    Ok(
        (event.eq("permanent.enter.self")? && (condition.is_none() || matching))
            || (event.eq("permanent.enter")? && matching),
    )
}

fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let body = program.getattr("effects")?;
    let target = program.getattr("target_schema")?;
    let mut present = false;
    let children = call(
        py,
        "quorune.rules.effect_shape_walkers",
        "nested_effects",
        ((&body, program.getattr("handlers")?),),
        None,
    )?;
    for effect in children.try_iter()? {
        present |= marks(&effect?)?;
    }
    if !present
        && !(map(&target)? && target.contains(FIELD)?)
        && !program.getattr("capability_dependencies")?.contains(CAP)?
    {
        return tuple(py, &[]);
    }
    let required = node(&body, &target, &program.getattr("coverage")?)?;
    if !truth(&required)?
        || !source_event(
            &program.getattr("event")?,
            &program.getattr("event_condition")?,
        )?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || truth(&program.getattr("handlers")?)?
    {
        return Err(invalid(
            "The attached graveyard return requires its original untimed entering Aura ability",
        ));
    }
    Ok(required)
}

fn compiled<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let spell = if binding.getattr("active_zone")?.eq("battlefield")? {
        source_event(
            &binding.getattr("event")?.getattr("value")?,
            &binding.getattr("event_condition")?,
        )?
    } else {
        false
    };
    if !spell || !binding.getattr("body")?.eq(body)? {
        return Ok(none(py));
    }
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let normalized = string(py, " ").call_method1("join", (body.call_method0("split")?,))?;
    let text = concat!(
        r"Return any number of target Aura and/or Equipment cards ",
        r"(?:that could be attached to enchanted creature )?from your graveyard ",
        r"to the battlefield attached to enchanted creature[.]?"
    );
    if regex
        .call_method1("fullmatch", (text, normalized, regex.getattr("I")?))?
        .is_none()
    {
        return Ok(none(py));
    }
    let mechanics = tuple(
        py,
        &[
            MECHANIC,
            "fixed-target-reanimation",
            "fixed-target-reanimation-set",
            "fixed-homogeneous-target-set",
            "cr-115-targets",
        ]
        .into_iter()
        .map(|m| string(py, m))
        .collect::<Vec<_>>(),
    )?;
    let syntax = tuple(
        py,
        &[
            string(py, "source-aura-owned-graveyard-attachments-v1"),
            tuple(py, &[action(py)?])?,
            target(py)?,
            mechanics,
        ],
    )?;
    tuple(py, &[syntax, PyBool::new(py, true).as_any().clone()])
}

fn original_target<'py>(host: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let ctx = item.getattr("context")?;
    let flag = attr(py, ATTACHMENT, "ATTACHMENT_INFORMATION_VERSION")?;
    if !exact_int(&lookup(&ctx, &flag)?, 1)? {
        return Err(invalid(
            "Attached return requires versioned prior source attachment information",
        ));
    }
    let current = item.getattr("source_object_id")?;
    let logical = get(&ctx, "source_logical_object_id")?;
    if !exact_text(&current)? || !exact_text(&logical)? {
        return Err(invalid("Attached return lost its original source"));
    }
    let args = fields!(py,"source_object_id"=>current,"source_logical_object_id"=>logical);
    call(
        py,
        ATTACHMENT,
        "resolve_source_attachment",
        (
            cards(host)?,
            get(&ctx, "source_attachment_snapshot")?,
            relation(py)?,
        ),
        Some(&args),
    )
}
fn receipt<'py>(host: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let recipient = original_target(host, item)?;
    let value = if recipient.is_none() {
        none(py)
    } else {
        fields!(py,"object_id"=>recipient.getattr("object_id")?,"logical_object_id"=>recipient.getattr("logical_object_id")?,
            "ref"=>recipient.getattr("ref")?).into_any()
    };
    Ok(fields!(py,"schema_version"=>1,"target"=>value).into_any())
}
fn bind<'py>(
    host: &Value<'py>,
    schema: &Value<'py>,
    item: &Value<'py>,
    program: &Value<'py>,
) -> PyResult<Value<'py>> {
    if !map(schema)? || !schema.contains(FIELD)? {
        return Ok(schema.clone());
    }
    if program.is_none()
        || !truth(&runtime(program)?)?
        || !thaw(schema)?.eq(target(host.py())?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (program,))?)?
    {
        return Err(invalid(
            "The attached return target is outside its original source ability",
        ));
    }
    let result = dict_copy(schema)?;
    result.set_item(FIELD, receipt(host, item)?)?;
    Ok(result.into_any())
}
fn modeled_target<'py>(host: &Value<'py>, descriptor: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    if !map(descriptor)?
        || !exact_fields(descriptor, &["schema_version", "target"])?
        || !exact_int(&get(descriptor, "schema_version")?, 1)?
    {
        return Err(invalid(
            "The graveyard attachment target was not bound by its authoritative stack",
        ));
    }
    let target = descriptor.get_item("target")?;
    if target.is_none() {
        return Ok(target);
    }
    if !map(&target)? || !exact_fields(&target, &["object_id", "logical_object_id", "ref"])? {
        return Err(invalid(
            "The retained attachment target incarnation is malformed",
        ));
    }
    let object = lookup(&cards(host)?, &get(&target, "object_id")?)?;
    if object.is_none()
        || !object.getattr("zone")?.eq("battlefield")?
        || truth(&object.getattr("phased_out")?)?
        || !object.getattr("ref")?.eq(get(&target, "ref")?)?
        || !object
            .getattr("logical_object_id")?
            .eq(get(&target, "logical_object_id")?)?
    {
        return Ok(none(py));
    }
    Ok(object)
}

fn eligible<'py>(
    host: &Value<'py>,
    model: &Value<'py>,
    recipient: &Value<'py>,
    controller: &Value<'py>,
) -> PyResult<Option<&'static str>> {
    let py = host.py();
    if recipient.is_none()
        || model.is_none()
        || !model.getattr("zone")?.eq("graveyard")?
        || !model.getattr("owner")?.eq(controller)?
        || !truth(&model.getattr("is_card_object")?)?
    {
        return Ok(None);
    }
    let facts = host.call_method1("_effective_card_data", (model,))?;
    let line = get(&facts, "type_line")?;
    let groups = host.call_method1("_type_parts", (line,))?;
    let types = groups.get_item(0)?;
    let subtypes = groups.get_item(1)?;
    let target_ref = recipient.getattr("ref")?;
    if types.contains("enchantment")? && subtypes.contains("aura")? {
        if types.contains("creature")? {
            return Ok(None);
        }
        let spec = host.call_method1("_compiled_enchant_spec", (model,))?;
        if spec.is_none() {
            return Ok(None);
        }
        let projected = call(
            py,
            "quorune.aura",
            "legal_aura_target_refs",
            (host, model, spec),
            Some(&fields!(py,"controller"=>controller,"as_target"=>false)),
        )?;
        return Ok(if projected.contains(target_ref)? {
            Some("aura")
        } else {
            None
        });
    }
    if types.contains("artifact")?
        && subtypes.contains("equipment")?
        && truth(&call(
            py,
            "quorune.rules.attachment_actions",
            "equipment_attachment_is_legal",
            (host, model, recipient),
            None,
        )?)?
    {
        return Ok(Some("equipment"));
    }
    Ok(None)
}

fn lower<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let fixed = call(
        py,
        HOST,
        "_fixed_target_fields",
        (effect, context),
        Some(&fields!(py,"operation"=>OP,"replacements"=>true,
        "additional_fields"=>("schema_version","battlefield_controller","battlefield_tapped",FIELD,"recipient"))),
    )?;
    let marker = get(effect, FIELD)?;
    let candidate = get(effect, "recipient")?;
    let refs = fixed.get_item(0)?;
    if !exact_int(&get(effect, "schema_version")?, VERSION)?
        || !exact_int(&get(&marker, "schema_version")?, 1)?
        || !exact_fields(&marker, &["schema_version"])?
        || !get(effect, "announced_target_count")?.is(&PyBool::new(py, true))
        || !get(effect, "battlefield_tapped")?.is(&PyBool::new(py, false))
        || !get(effect, "battlefield_controller")?.eq("actor")?
        || (truth(&refs)? && !exact_text(&candidate)?)
    {
        return Err(invalid(
            "Graveyard attachment return needs a single owned target batch and its original attachment reference",
        ));
    }
    let controller = attr(
        py,
        "quorune.public_zone_moves",
        "PublicBattlefieldController",
    )?
    .getattr("ACTOR")?;
    let source = context.getattr("source")?;
    if source.is_none() {
        return Err(invalid("Attached return lost its own resolving Aura"));
    }
    let intent = call(
        py,
        OWNER,
        "GraveyardAttachedReturnIntent",
        (),
        Some(&fields!(py,
        "actor"=>context.getattr("actor")?,"object_refs"=>&refs,"expected_zones"=>("graveyard",),"destination"=>"battlefield",
        "reason"=>fixed.get_item(2)?,"owned_only"=>true,"battlefield_controller"=>controller,
        "replacement_selections"=>fixed.get_item(3)?,"stack_ref"=>source.getattr("stack_ref")?,"recipient_ref"=>candidate)),
    )?;
    call(
        py,
        HOST,
        "_target_set_plan",
        (OP, "generic.reanimate-target-set.v1", refs, intent),
        None,
    )
}

fn plan_entry<'py>(
    host: &Value<'py>,
    intent: &Value<'py>,
    selected: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let failure = || {
        rule(
            py,
            "An attached return lost its original resolving frame or graveyard targets",
        )
    };
    let state = host.getattr("state")?;
    let stack = state.getattr("stack")?;
    let item = stack.get_item(-1).map_err(|_| failure())?;
    let ctx = item.getattr("context")?;
    let kind = item.getattr("kind")?;
    let actor = intent.getattr("actor")?;
    let original = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if !item.getattr("ref")?.eq(intent.getattr("stack_ref")?)?
        || !item.getattr("controller")?.eq(&actor)?
        || (!kind.eq("triggered_ability")? && !kind.eq("triggered_ability_copy")?)
        || !get(&ctx, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&ctx, "targets_revalidated")?.is(&PyBool::new(py, true))
        || original.is_none()
        || !truth(&runtime(&original)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&original,))?)?
    {
        return Err(failure());
    }
    let target = original_target(host, &item)?;
    if target.is_none()
        || !target
            .getattr("ref")?
            .eq(intent.getattr("recipient_ref")?)?
    {
        return Err(failure());
    }
    let identity = call(
        py,
        "quorune.continuous_effect_model",
        "ContinuousObjectIdentity",
        (
            target.getattr("object_id")?,
            target.getattr("logical_object_id")?,
        ),
        None,
    )?;
    let ref_value = target.getattr("ref")?;
    let original_refs = item.getattr("targets")?;
    let raw = intent.getattr("object_refs")?;
    let mut all = Vec::new();
    for reference in original_refs.try_iter()? {
        let reference = reference?;
        if !reference.is_none() {
            all.push(reference);
        }
    }
    if !raw.eq(tuple(py, &all)?)? || selected.len()? != all.len() {
        return Err(failure());
    }
    let snapshots = get(&ctx, "target_snapshots")?;
    let auras = PyDict::new(py);
    let equipment = PyDict::new(py);
    let entry_faces = PyDict::new(py);
    for (card, ref_name) in selected.try_iter()?.zip(all) {
        let card = card?;
        let id = card.getattr("object_id")?;
        let snapshot = lookup(&snapshots, &ref_name)?;
        if !card.getattr("ref")?.eq(ref_name)?
            || !map(&snapshot)?
            || !get(&snapshot, "object_id")?.eq(&id)?
            || !get(&snapshot, "zone_change_counter")?.eq(card.getattr("zone_change_counter")?)?
        {
            return Err(failure());
        }
        match eligible(host, &card, &target, &actor)? {
            Some("aura") => auras.set_item(&id, &ref_value)?,
            Some("equipment") => equipment.set_item(&id, &identity)?,
            _ => return Err(failure()),
        }
        let record = host.call_method1("card_record", (&card,))?;
        if !record.is_none() && record.getattr("layout")?.eq("modal_dfc")? {
            entry_faces.set_item(id, record.getattr("faces")?.get_item(0)?.get_item("name")?)?;
        }
    }
    Ok(fields!(py,"aura_target_refs"=>auras,"equipment_entry_targets"=>equipment,"entry_faces"=>entry_faces).into_any())
}

fn commit<'py>(
    host: &Value<'py>,
    snapshots: &Value<'py>,
    plan: &Value<'py>,
    reason: &Value<'py>,
) -> PyResult<()> {
    if !truth(plan)? {
        return Ok(());
    }
    let py = host.py();
    let cards = cards(host)?;
    let marked = dict_copy(plan)?;
    let resolving = host
        .getattr("state")?
        .getattr("stack")?
        .get_item(-1)
        .map_err(|_| {
            rule(
                py,
                "Equipment entry attachments require their exact resolving ability",
            )
        })?;
    let frame = host
        .getattr("semantics")?
        .call_method1("get", (resolving.getattr("semantic_key")?,))?;
    let facts = resolving.getattr("context")?;
    if frame.is_none()
        || !truth(&runtime(&frame)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&frame,))?)?
        || !get(&facts, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&facts, "targets_revalidated")?.is(&PyBool::new(py, true))
    {
        return Err(rule(
            py,
            "Equipment entry attachments require their exact resolving ability",
        ));
    }
    let mut staged = Vec::new();
    for row in snapshots.try_iter()? {
        let row = row?;
        let source = row.get_item(0)?;
        let departed = row.get_item(1)?;
        let id = source.getattr("object_id")?;
        let Some(target) = marked.get_item(&id)? else {
            continue;
        };
        if !source.getattr("zone")?.eq("battlefield")?
            || !departed.getattr("origin")?.eq("graveyard")?
            || source
                .getattr("logical_object_id")?
                .eq(departed.getattr("logical_object_id")?)?
        {
            continue;
        }
        let object = lookup(&cards, &target.getattr("object_id")?)?;
        if object.is_none()
            || !object.getattr("zone")?.eq("battlefield")?
            || truth(&object.getattr("phased_out")?)?
            || !target
                .getattr("logical_object_id")?
                .eq(object.getattr("logical_object_id")?)?
        {
            continue;
        }
        if truth(&call(
            py,
            "quorune.rules.attachment_actions",
            "equipment_attachment_is_legal",
            (host, &source, &object),
            None,
        )?)? {
            staged.push((source, object));
        }
    }
    for (source, target) in staged {
        let state = host.getattr("state")?;
        let args = fields!(py,"source_timestamp"=>source.getattr("zone_timestamp")?,"players"=>state.getattr("players")?);
        let changed = call(
            py,
            "quorune.attachments",
            "attach_objects",
            (&cards, &source, &target),
            Some(&args),
        )?;
        if truth(&changed.getattr("changed")?)? {
            if truth(&call(
                py,
                "quorune.rules.reconfigure",
                "source_has_reconfigure",
                (host, &source),
                None,
            )?)? {
                call(
                    py,
                    "quorune.rules.reconfigure",
                    "commit_reconfigure_attachment_effect",
                    (host, &source, &target),
                    None,
                )?;
            }
            let from = source.getattr("ref")?;
            let to = target.getattr("ref")?;
            let details = fields!(py,"attachment"=>&from,"attachment_kind"=>"equipment","creature"=>&to,"reason"=>reason);
            let text = format!("{} became attached to {}.", from.str()?, to.str()?);
            let options = fields!(py,"importance"=>2,"changed_objects"=>(source.getattr("object_id")?,target.getattr("object_id")?));
            host.call_method(
                "_log",
                (
                    source.getattr("controller")?,
                    "attachment.attach",
                    text,
                    details,
                ),
                Some(&options),
            )?;
        }
    }
    Ok(())
}

#[pyclass(module = "_quorune_rules_native")]
pub struct GraveyardAttachedReturn;
#[pymethods]
impl GraveyardAttachedReturn {
    #[staticmethod]
    fn attachment_source_return_route(
        text: &str,
    ) -> Option<(&'static str, &'static str, bool, u8)> {
        let body = text
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase()
            .replace('’', "'");
        match body.as_str() {
            "return this card from your graveyard to the battlefield." => {
                Some(("controller", "immediate", false, 1))
            }
            "return this card to the battlefield at the beginning of the next end step." => {
                Some(("any", "next_end_step", false, 1))
            }
            "return this card to the battlefield transformed under your control." => {
                Some(("any", "immediate", true, 1))
            }
            "return this card to its owner's hand." => Some(("any", "immediate", false, 2)),
            _ => None,
        }
    }

    #[staticmethod]
    fn compiler_node<'py>(options: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
        compiler_node(options)
    }
    #[staticmethod]
    fn validate_intent(intent: &Value<'_>) -> PyResult<()> {
        let py = intent.py();
        let recipient = intent.getattr("recipient_ref")?;
        let controller = attr(
            py,
            "quorune.public_zone_moves",
            "PublicBattlefieldController",
        )?
        .getattr("ACTOR")?;
        if !exact_text(&intent.getattr("stack_ref")?)?
            || !intent.getattr("expected_zones")?.eq(("graveyard",))?
            || !intent.getattr("destination")?.eq("battlefield")?
            || !intent.getattr("battlefield_controller")?.is(&controller)
            || !truth(&intent.getattr("owned_only")?)?
            || truth(&intent.getattr("controlled_only")?)?
            || truth(&intent.getattr("battlefield_tapped")?)?
            || (truth(&intent.getattr("object_refs")?)? && !exact_text(&recipient)?)
        {
            return Err(invalid(
                "Attached return requires the original owned public graveyard targets and recipient",
            ));
        }
        Ok(())
    }

    #[staticmethod]
    pub(crate) fn marks(effect: &Value<'_>) -> PyResult<bool> {
        marks(effect)
    }
    #[staticmethod]
    fn compile<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
        compiled(binding, body)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        node(effects, schema, mechanics)
    }
    #[staticmethod]
    fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        runtime(program)
    }
    #[staticmethod]
    fn bind<'py>(
        host: &Value<'py>,
        schema: &Value<'py>,
        item: &Value<'py>,
        program: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        bind(host, schema, item, program)
    }
    #[staticmethod]
    fn candidate<'py>(
        host: &Value<'py>,
        binding: &Value<'py>,
        card: &Value<'py>,
        controller: &Value<'py>,
    ) -> PyResult<bool> {
        Ok(eligible(host, card, &modeled_target(host, binding)?, controller)?.is_some())
    }
    #[staticmethod]
    pub(crate) fn lower<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        lower(effect, context)
    }
    #[staticmethod]
    fn plan<'py>(
        host: &Value<'py>,
        intent: &Value<'py>,
        cards: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        plan_entry(host, intent, cards)
    }
    #[staticmethod]
    fn committed<'py>(
        host: &Value<'py>,
        snapshots: &Value<'py>,
        plan: &Value<'py>,
        reason: &Value<'py>,
    ) -> PyResult<()> {
        commit(host, snapshots, plan, reason)
    }
}

fn compiler_node<'py>(options: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
    let py = options.py();
    let field = |name: &str| -> PyResult<Value<'py>> { options.as_any().get_item(name) };
    let material = field("material_line")?;
    let body = string(py, " ").call_method1("join", (material.call_method0("split")?,))?;
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let pattern = concat!(
        r"When (?P<source>[^,]+?) enters(?: the battlefield)?, return any number of target Aura and/or Equipment cards ",
        r"(?:that could be attached to enchanted creature )?from your graveyard ",
        r"to the battlefield attached to enchanted creature[.]?"
    );
    let parsed = regex.call_method1("fullmatch", (pattern, body, regex.getattr("I")?))?;
    if parsed.is_none() {
        return Ok(none(py));
    }
    let source = parsed.get_item("source")?;
    let current = call(
        py,
        "quorune.rules.source_references",
        "SourceReferenceSpec",
        (field("card_name")?,),
        None,
    )?;
    let keyword = source.call_method0("casefold")?;
    if !keyword.eq("this aura")?
        && !keyword.eq("this enchantment")?
        && !truth(&current.call_method1("matches", (&source,))?)?
    {
        return Ok(none(py));
    }
    let needed = caps(py)?;
    let gate = call(
        py,
        "quorune.compiler.dependency_gate",
        "explicit_capabilities_gate",
        (needed,),
        Some(
            &fields!(py,"capability_registry"=>field("capability_registry")?,"capability_profile"=>field("capability_profile")?),
        ),
    )?;
    let allowed = gate.getattr("blockers")?;
    let text = field("line")?;
    let span = field("span")?;
    let closure = gate.getattr("closure")?;
    let trace = truth(&closure)?;
    let residuals = if truth(&allowed)? {
        let description = fields!(py,"kind"=>"dependency_contract","text"=>&text,"span"=>&span,"blockers"=>allowed,
            "reason"=>"Attached graveyard return requires the original Aura and its atomic public entry transaction");
        let child = call(
            py,
            "quorune.compiler.ir_model",
            "append_residual",
            (field("residuals")?,),
            Some(&description),
        )?;
        tuple(py, &[child])?
    } else {
        tuple(py, &[])?
    };
    let coverage = tuple(
        py,
        &[
            string(py, MECHANIC),
            string(py, "cr-603-handling-triggered-abilities"),
            string(py, "cr-115-targets"),
            string(py, "fixed-target-reanimation"),
            string(py, "fixed-target-reanimation-set"),
            string(py, "fixed-homogeneous-target-set"),
            string(py, "fixed-typed-event-effect-trigger"),
        ],
    )?;
    let kwargs = fields!(py,"node_id"=>field("node_id")?,"kind"=>"triggered_ability","text"=>text,"span"=>span,
        "active_zone"=>"battlefield","event"=>"permanent.enter.self","lowerable"=>true,"exact"=>!truth(&residuals)?,
        "template_id"=>"source-aura-owned-graveyard-attachments-v1","effects"=>tuple(py,&[action(py)?])?,
        "target_schema"=>target(py)?,"residual_ids"=>residuals,"mechanics"=>coverage,
        "runtime_coverage"=>(attr(py,"quorune.ability_fragments","CURRENT_ABILITY_FRAGMENT_COVERAGE")?,),
        "capability_dependencies"=>gate.getattr("capabilities")?,
        "capability_closure"=>if trace{closure.getattr("reachable")?}else{tuple(py,&[])?},
        "capability_profile"=>if trace{closure.getattr("profile")?}else{none(py)},
        "capability_fingerprint"=>if trace{closure.getattr("fingerprint")?}else{none(py)});
    call(
        py,
        "quorune.compiler.ir_model",
        "OracleNode",
        (),
        Some(&kwargs),
    )
}
