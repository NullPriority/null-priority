//! Canonical destruction lowering and replacement continuation codecs.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyList, PyString};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, fields, get, map, sequence, string, truth, tuple,
    values,
};

const RULES: &str = "quorune.rules.qualified_destruction";
const INTENTS: &str = "quorune.semantic_runtime.intents";
const AFFECTED: &str = "quorune.affected_permanents";
const SOURCE: &str = "source_incarnation_exclusion_version";

fn runtime_error(py: Python<'_>, msg: &str, choice: bool) -> PyErr {
    let (module, class) = if choice {
        ("quorune.semantic_choices.model", "SemanticChoiceError")
    } else {
        ("quorune.semantic_runtime.context", "SemanticNodeError")
    };
    match attr(py, module, class).and_then(|class| class.call1((msg,))) {
        Ok(value) => PyErr::from_value(value),
        Err(err) => err,
    }
}

fn wrap(error: PyErr, py: Python<'_>, choice: bool) -> PyErr {
    if !error.is_instance_of::<PyTypeError>(py) && !error.is_instance_of::<PyValueError>(py) {
        return error;
    }
    let displayed = error.to_string();
    let message = error.value(py).str();
    let result = runtime_error(
        py,
        message
            .as_ref()
            .ok()
            .and_then(|value| value.to_str().ok())
            .unwrap_or(&displayed),
        choice,
    );
    result.set_cause(py, Some(error));
    result
}

fn is_kind(value: &Value<'_>, kind: &str) -> PyResult<bool> {
    value.is_instance(&attr(value.py(), INTENTS, kind)?)
}
fn good_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && value.len()? != 0)
}

fn checked_followup<'py>(effect: &Value<'py>, name: &str) -> PyResult<Value<'py>> {
    let py = effect.py();
    if !effect.contains("followup")? {
        return Ok(py.None().into_bound(py));
    }
    let value = effect.get_item("followup")?;
    match name {
        "one" => call(
            py,
            "quorune.rules.nonbasic_land_source_untap",
            "decode_single_destruction_followup",
            (value,),
            None,
        ),
        _ => call(
            py,
            "quorune.rules.controlled_destruction_source_counters",
            "decode_announced_destruction_followup",
            (value,),
            Some(&fields!(py, "resolved" => true)),
        ),
    }
}

fn plan<'py>(handler: &Value<'py>, intent: &Value<'py>) -> PyResult<Value<'py>> {
    let py = handler.py();
    call(
        py,
        INTENTS,
        "IntentPlan",
        (),
        Some(&fields!(py, "operation" => handler.getattr("operation")?,
        "handler_id" => handler.getattr("handler_id")?, "intents" => (intent,))),
    )
}

fn lower_destroy<'py>(
    handler: &Value<'py>,
    effect: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let scope = fields!(py, "operation" => handler.getattr("operation")?, "reference_field" => "card",
                        "family_label" => "Destroy", "allow_replacement_selections" => true,
                        "additional_allowed_fields" => ("regeneration_prohibited", "followup"));
    let parts = call(
        py,
        "quorune.semantic_runtime.direct_target_fields",
        "validate_direct_target_effect",
        (effect, context),
        Some(&scope),
    )?;
    let prohibit = effect.contains("regeneration_prohibited")?;
    if prohibit && !get(effect, "regeneration_prohibited")?.is(&PyBool::new(py, true)) {
        return Err(runtime_error(
            py,
            "Destroy regeneration prohibition must be true when present",
            false,
        ));
    }
    if prohibit && effect.contains("followup")? {
        return Err(runtime_error(
            py,
            "This follow-up requires ordinary destruction",
            false,
        ));
    }
    let follow = checked_followup(effect, "one").map_err(|error| wrap(error, py, false))?;
    let args = fields!(py, "actor" => context.getattr("actor")?, "object_ref" => parts.getattr("object_ref")?,
        "reason" => parts.getattr("reason")?, "regeneration_prohibited" => prohibit,
        "replacement_selections" => parts.getattr("replacement_selections")?, "followup" => follow);
    plan(
        handler,
        &call(py, INTENTS, "DestroyPermanentIntent", (), Some(&args))?,
    )
}

fn qualified_target(value: &Value<'_>, name: &str) -> PyResult<bool> {
    truth(&call(value.py(), RULES, name, (value,), None)?)
}

fn spec_is<'py>(value: &Value<'py>, class: &str) -> PyResult<bool> {
    value.is_instance(&attr(value.py(), RULES, class)?)
}

fn destruction_set<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let raw = get(effect, "set")?;
    let parser = if effect.contains(SOURCE)? {
        Some("source_incarnation_excluding_destruction")
    } else if qualified_target(&raw, "is_relative_power_destruction_set")? {
        Some("relative_power_destruction_instruction")
    } else if qualified_target(&raw, "is_same_name_anchored_destruction_set")? {
        Some("same_name_anchored_destruction_instruction")
    } else {
        None
    };
    if let Some(parser) = parser {
        call(
            py,
            RULES,
            parser,
            (effect,),
            Some(&fields!(py, "resolved" => true)),
        )
    } else {
        attr(py, AFFECTED, "AffectedPermanentSetSpec")?.call_method1("from_dict", (raw,))
    }
}

fn ordered_names(fields: &Value<'_>, allow: &[&str], present: bool) -> PyResult<Vec<String>> {
    let mut result = Vec::new();
    if present {
        for name in allow {
            if !fields.contains(*name)? {
                result.push((*name).to_owned());
            }
        }
    } else {
        for field in fields.try_iter()? {
            let field = field?;
            let name: String = field.extract()?;
            if !allow.contains(&name.as_str()) {
                result.push(name);
            }
        }
    }
    result.sort();
    Ok(result)
}

fn lower_set<'py>(
    handler: &Value<'py>,
    effect: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let known = [
        "op",
        "source",
        "set",
        "followup",
        "regeneration_prohibited",
        SOURCE,
        "reason",
        "_replacement_selections",
    ];
    for (keys, is_missing, message) in [
        (&known[..], false, "Destroy-set effect has unknown fields: "),
        (&known[..3], true, "Destroy-set effect is missing fields: "),
    ] {
        let bad = ordered_names(effect, keys, is_missing)?;
        if !bad.is_empty() {
            return Err(runtime_error(
                py,
                &format!("{message}{}", bad.join(", ")),
                false,
            ));
        }
    }
    if !get(effect, "op")?.eq(handler.getattr("operation")?)? {
        return Err(runtime_error(
            py,
            "Destroy-set operation is unsupported",
            false,
        ));
    }
    let spec = destruction_set(effect).map_err(|err| wrap(err, py, false))?;
    let relation = attr(py, AFFECTED, "PermanentControllerRelation")?.getattr("TARGET_PLAYER")?;
    if spec.getattr("controller_relation")?.is(relation) {
        let mut target = spec.getattr("target_controller")?;
        if !truth(&target)? {
            target = string(py, "");
        }
        context.getattr("query")?.call_method1(
            "require_active_seat",
            (call(py, "builtins", "str", (target,), None)?,),
        )?;
    }
    let source = get(effect, "source")?;
    if effect.contains(SOURCE)? {
        let bound = context.getattr("source")?;
        if bound.is_none() || (!source.is_none() && !source.eq(bound.getattr("card_ref")?)?) {
            return Err(runtime_error(
                py,
                "Source-incarnation destruction must use its resolving source",
                false,
            ));
        }
    }
    if spec_is(&spec, "SameNameAnchoredDestructionSetSpec")? {
        let bound = context.getattr("source")?;
        if bound.is_none() || !spec.getattr("stack_ref")?.eq(bound.getattr("stack_ref")?)? {
            return Err(runtime_error(
                py,
                "Same-name destruction must belong to its resolving stack object",
                false,
            ));
        }
    }
    if !source.is_none() && !good_text(&source)? {
        return Err(runtime_error(
            py,
            "Destroy-set source must be a nonempty permanent reference",
            false,
        ));
    }
    if source.is_none() && truth(&spec.getattr("exclude_source")?)? {
        return Err(runtime_error(
            py,
            "Source-excluding destroy-set effects require a source",
            false,
        ));
    }
    let mut reason = get(effect, "reason")?;
    if !reason.is_none() && !good_text(&reason)? {
        return Err(runtime_error(
            py,
            "Destroy-set reason must be a nonempty string",
            false,
        ));
    }
    if reason.is_none() {
        reason = context.getattr("default_reason")?;
    }
    let prohibit = effect.contains("regeneration_prohibited")?;
    if prohibit && !get(effect, "regeneration_prohibited")?.is(&PyBool::new(py, true)) {
        return Err(runtime_error(
            py,
            "Destroy-set regeneration prohibition must be true when present",
            false,
        ));
    }
    let selections = get(effect, "_replacement_selections")?;
    if !selections.is_none() && !sequence(&selections) {
        return Err(runtime_error(
            py,
            "Destroy-set replacement selections must be an array",
            false,
        ));
    }
    let selected = if selections.is_none() {
        tuple(py, &[])?
    } else {
        tuple(py, &values(&selections)?)?
    };
    let follow = if effect.contains("followup")? {
        attr(
            py,
            "quorune.rules.destruction_result_model",
            "DestructionFollowup",
        )?
        .call_method1("from_destruction_effect", (effect,))
        .map_err(|err| {
            if err.is_instance_of::<PyValueError>(py) {
                wrap(err, py, false)
            } else {
                err
            }
        })?
    } else {
        py.None().into_bound(py)
    };
    let fields = fields!(py, "actor" => context.getattr("actor")?, "spec" => spec, "reason" => reason, "source_ref" => source,
                         "regeneration_prohibited" => prohibit, "replacement_selections" => selected, "followup" => follow);
    let command =
        call(py, INTENTS, "DestroyPermanentSetIntent", (), Some(&fields)).map_err(|err| {
            if err.is_instance_of::<PyValueError>(py) {
                wrap(err, py, false)
            } else {
                err
            }
        })?;
    plan(handler, &command)
}

fn intent_identity<'py>(intent: &Value<'py>) -> PyResult<(String, Value<'py>)> {
    let py = intent.py();
    let fields = fields!(py, "actor" => intent.getattr("actor")?, "reason" => intent.getattr("reason")?,
        "regeneration_prohibited" => intent.getattr("regeneration_prohibited")?);
    let one = is_kind(intent, "DestroyPermanentIntent")?;
    let targets = is_kind(intent, "DestroyPermanentTargetsIntent")?;
    let kind = if one || targets {
        let after = intent.getattr("followup")?;
        if !after.is_none() {
            fields.set_item("followup", after.call_method0("to_dict")?)?;
        }
        if one {
            fields.set_item("object_ref", intent.getattr("object_ref")?)?;
            "destroy_permanent"
        } else {
            fields.set_item(
                "object_refs",
                PyList::new(py, values(&intent.getattr("object_refs")?)?)?,
            )?;
            "destroy_permanent_targets"
        }
    } else if is_kind(intent, "DestroyPermanentSetIntent")? {
        fields.set_item("spec", intent.getattr("spec")?.call_method0("to_dict")?)?;
        fields.set_item("source_ref", intent.getattr("source_ref")?)?;
        let ordered = intent.getattr("ordered_exclusion")?;
        if !ordered.is_none() {
            fields.set_item("ordered_exclusion", ordered.call_method0("to_dict")?)?;
        }
        let old = intent.getattr("excluded_created_tokens")?;
        if truth(&old)? {
            let entries = old
                .try_iter()?
                .map(|identity| identity?.call_method0("to_dict"))
                .collect::<PyResult<Vec<_>>>()?;
            fields.set_item("excluded_created_tokens", PyList::new(py, entries)?)?;
        }
        "destroy_permanent_set"
    } else {
        return Err(runtime_error(
            py,
            "Destruction continuation intent is not typed",
            true,
        ));
    };
    Ok((kind.to_owned(), fields.into_any()))
}

fn decode_spec<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    for (test, class, message, has_stack) in [
        (
            "is_same_name_anchored_destruction_set",
            "SameNameAnchoredDestructionSetSpec",
            "Same-name destruction continuation requires resolved stack and target",
            true,
        ),
        (
            "is_relative_power_destruction_set",
            "RelativePowerDestructionSetSpec",
            "Relative-power destruction continuation requires its resolved target",
            false,
        ),
    ] {
        if !qualified_target(value, test)? {
            continue;
        }
        let spec = attr(py, RULES, class)?.call_method1("from_dict", (value,))?;
        if truth(
            &spec
                .getattr("target_ref")?
                .call_method1("startswith", ("$",))?,
        )? || (has_stack
            && truth(
                &spec
                    .getattr("stack_ref")?
                    .call_method1("startswith", ("$",))?,
            )?)
        {
            return Err(PyValueError::new_err(message));
        }
        return Ok(spec);
    }
    attr(py, AFFECTED, "AffectedPermanentSetSpec")?.call_method1("from_dict", (value,))
}

fn validate_identity<'py>(kind: &str, input: &Value<'py>) -> PyResult<Value<'py>> {
    let py = input.py();
    let mut expected = vec!["actor", "reason", "regeneration_prohibited"];
    let class = match kind {
        "destroy_permanent" => {
            expected.push("object_ref");
            "DestroyPermanentIntent"
        }
        "destroy_permanent_targets" => {
            expected.push("object_refs");
            "DestroyPermanentTargetsIntent"
        }
        "destroy_permanent_set" => {
            expected.extend(["spec", "source_ref"]);
            "DestroyPermanentSetIntent"
        }
        _ => {
            return Err(runtime_error(
                py,
                "Destruction continuation fields are malformed",
                true,
            ));
        }
    };
    if !map(input)? {
        return Err(runtime_error(
            py,
            "Destruction continuation fields are malformed",
            true,
        ));
    }
    if input.contains("followup")? {
        expected.push("followup");
    }
    let set = kind == "destroy_permanent_set";
    let ordered = set && input.contains("ordered_exclusion")?;
    let excluded = set && input.contains("excluded_created_tokens")?;
    if ordered {
        expected.push("ordered_exclusion");
    }
    if excluded {
        expected.push("excluded_created_tokens");
    }
    if !exact_fields(input, &expected)? {
        return Err(runtime_error(
            py,
            "Destruction continuation fields are malformed",
            true,
        ));
    }
    if !good_text(&get(input, "actor")?)? || !good_text(&get(input, "reason")?)? {
        return Err(runtime_error(
            py,
            "Destruction continuation actor or reason is malformed",
            true,
        ));
    }
    let read = || -> PyResult<Value<'py>> {
        let data = dict_copy(input)?;
        if set {
            data.set_item("spec", decode_spec(&get(input, "spec")?)?)?;
            if ordered {
                let value = attr(
                    py,
                    "quorune.ordered_incarnation_exclusion",
                    "OrderedIncarnationExclusion",
                )?
                .call_method1("from_dict", (get(input, "ordered_exclusion")?,))?;
                data.set_item("ordered_exclusion", value)?;
            }
            if excluded {
                let rows = get(input, "excluded_created_tokens")?;
                if !sequence(&rows) || !truth(&rows)? {
                    return Err(PyValueError::new_err(
                        "Destruction exemption payload must contain committed token incarnations",
                    ));
                }
                let identity = attr(
                    py,
                    "quorune.continuous_effect_model",
                    "ContinuousObjectIdentity",
                )?;
                let entries = rows
                    .try_iter()?
                    .map(|row| identity.call_method1("from_dict", (row?,)))
                    .collect::<PyResult<Vec<_>>>()?;
                data.set_item("excluded_created_tokens", tuple(py, &entries)?)?;
            }
        } else {
            if kind == "destroy_permanent" && !good_text(&get(input, "object_ref")?)? {
                return Err(PyValueError::new_err(
                    "Destruction object reference is malformed",
                ));
            }
            if input.contains("followup")? {
                data.set_item(
                    "followup",
                    checked_followup(
                        input,
                        if kind == "destroy_permanent" {
                            "one"
                        } else {
                            "targets"
                        },
                    )?,
                )?;
            }
        }
        call(py, INTENTS, class, (), Some(&data))
    };
    Ok(intent_identity(&read().map_err(|err| wrap(err, py, true))?)?.1)
}

#[pyclass]
pub(crate) struct DestructionIntents;

#[pymethods]
impl DestructionIntents {
    #[staticmethod]
    fn lower_target<'py>(
        handler: &Value<'py>,
        effect: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        lower_destroy(handler, effect, context)
    }
    #[staticmethod]
    fn lower_set<'py>(
        handler: &Value<'py>,
        effect: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        lower_set(handler, effect, context)
    }
    #[staticmethod]
    fn identity<'py>(intent: &Value<'py>) -> PyResult<(String, Value<'py>)> {
        intent_identity(intent)
    }
    #[staticmethod]
    fn validate_identity<'py>(kind: &str, value: &Value<'py>) -> PyResult<Value<'py>> {
        validate_identity(kind, value)
    }
}
