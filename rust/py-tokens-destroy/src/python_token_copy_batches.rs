//! Versioned copy cohorts for the established simultaneous token creation owner.

use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PySet};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_int, fields, get, map, string, truth, tuple,
};

pub(super) const MODEL: &str = "quorune.token_copy_recipes";
const QUERY: &str = "quorune.object_predicate";
const FIXED: &str = "quorune.fixed_token_production";
const BATCH: &str = "copy_batch";
pub(crate) const ANNOUNCED_PERMANENT_MULTICOPY_VERSION: u8 = 8;

fn error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, MODEL, "TokenCopyRecipeError").and_then(|kind| kind.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(failure) => failure,
    }
}

fn kind_value(spec: &Value<'_>) -> PyResult<String> {
    spec.getattr("kind")?.getattr("value")?.extract()
}
fn copy_effect<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
    let py = spec.py();
    let descriptor = fields!(py, "schema_version" => spec.getattr("schema_version")?, "kind" => kind_value(spec)?);
    if kind_value(spec)? == "controller_entered_chosen_tokens" {
        descriptor.set_item(
            "predicate",
            attr(
                py,
                "quorune.entry_designations",
                "CHOSEN_CREATURE_TYPE_TARGET_PREDICATE",
            )?,
        )?;
    }
    let instruction = fields!(py, "op" => "create_token_batch", "controller" => "$controller");
    instruction.set_item(BATCH, descriptor)?;
    Ok(instruction.into_any())
}

fn batch_from_effect<'py>(
    class: &Value<'py>,
    effect: &Value<'py>,
    actor: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let expected = if actor.is_none() {
        string(py, "$controller")
    } else {
        actor.clone()
    };
    let required = ["op", "controller", BATCH];
    let additions = ["_runtime_source", "_replacement_selections", "reason"];
    let message = "Token copy batch requires a closed creation instruction and its controller";
    if !map(effect)?
        || !get(effect, "op")?.eq("create_token_batch")?
        || !get(effect, "controller")?.eq(expected)?
    {
        return Err(error(py, message));
    }
    for field in required {
        if !effect.contains(field)? {
            return Err(error(py, message));
        }
    }
    for field in effect.try_iter()? {
        let field = field?;
        let Some(name) = field.extract::<String>().ok() else {
            return Err(error(py, message));
        };
        if !required.contains(&name.as_str())
            && (actor.is_none() || !additions.contains(&name.as_str()))
        {
            return Err(error(py, message));
        }
    }
    let descriptor = effect.get_item(BATCH)?;
    if !map(&descriptor)? {
        return Err(error(
            py,
            "Token copy batch requires a complete versioned model selection",
        ));
    }
    let read = || -> PyResult<Value<'py>> {
        let kind = call(
            py,
            MODEL,
            "TokenCopyBatchKind",
            (descriptor.get_item("kind")?,),
            None,
        )?;
        class.call1((kind, descriptor.get_item("schema_version")?))
    };
    let spec = read().map_err(|cause| {
        if !cause.is_instance_of::<pyo3::exceptions::PyKeyError>(py)
            && !cause.is_instance_of::<pyo3::exceptions::PyTypeError>(py)
            && !cause.is_instance_of::<pyo3::exceptions::PyValueError>(py)
        {
            return cause;
        }
        let failure = error(py, "Token copy batch model selection is unknown");
        failure.set_cause(py, Some(cause));
        failure
    })?;
    let read_only = call(
        py,
        "quorune.replacement.immutable",
        "thaw_value",
        (descriptor,),
        None,
    )?;
    if !read_only.eq(copy_effect(&spec)?.get_item(BATCH)?)? {
        return Err(error(
            py,
            "Token copy batch requires its exact versioned model selection",
        ));
    }
    Ok(spec)
}

#[pyclass]
pub(crate) struct TokenCopyBatches;

#[pymethods]
impl TokenCopyBatches {
    #[staticmethod]
    fn announced_permanent_copy_node<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = effects.py();
        if effects.len()? != 1
            || !mechanics.contains("mana-announced-target-set")?
            || !mechanics.contains("current-battlefield-token-copy-batch")?
            || !mechanics.contains("cr-115-targets")?
        {
            return tuple(py, &[]);
        }
        let effect = effects.get_item(0)?;
        if !Self::marks_permanent_multicopy(&effect)? {
            return tuple(py, &[]);
        }
        let class = attr(py, MODEL, "TokenCopyBatchSpec")?;
        let spec = batch_from_effect(&class, &effect, &py.None().into_bound(py))?;
        let converted = call(
            py,
            "quorune.replacement.immutable",
            "thaw_value",
            (target,),
            None,
        )?;
        if !converted.eq(Self::target_schema(&spec)?)? {
            return tuple(py, &[]);
        }
        Self::dependencies(&spec)
    }

    #[staticmethod]
    fn marks_permanent_multicopy(value: &Value<'_>) -> PyResult<bool> {
        let descriptor = get(value, BATCH)?;
        Ok(map(&descriptor)?
            && (get(&descriptor, "kind")?.eq("announced_permanent_multicopies")?
                || get(&descriptor, "schema_version")?
                    .eq(ANNOUNCED_PERMANENT_MULTICOPY_VERSION)?))
    }

    #[staticmethod]
    fn announced_permanent_copies<'py>(
        host: &Value<'py>,
        effect: &Value<'py>,
        item: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let error = || {
            error(
                py,
                "Announced permanent copies require their original spell, paid X, and revalidated target slots",
            )
        };
        let spec_class = attr(py, MODEL, "TokenCopyBatchSpec")?;
        let controller = item.getattr("controller")?;
        let spec = batch_from_effect(&spec_class, effect, &controller)?;
        let kind = item.getattr("kind")?;
        let ctx = item.getattr("context")?;
        let raw = get(effect, "_runtime_source")?;
        let program = host
            .getattr("semantics")?
            .call_method1("get", (item.getattr("semantic_key")?,))?;
        if kind_value(&spec)? != "announced_permanent_multicopies"
            || (!kind.eq("spell")? && !kind.eq("spell_copy")?)
            || !get(&ctx, "currently_resolving")?.is(&PyBool::new(py, true))
            || !get(&ctx, "targets_revalidated")?.is(&PyBool::new(py, true))
            || !map(&raw)?
            || !get(&raw, "stack_ref")?.eq(item.getattr("ref")?)?
            || program.is_none()
            || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        {
            return Err(error());
        }
        let effects = program.getattr("effects")?;
        let caps = Self::announced_permanent_copy_node(
            &effects,
            &program.getattr("target_schema")?,
            &program.getattr("coverage")?,
        )?;
        if !truth(&caps)? || effects.len()? != 1 {
            return Err(error());
        }
        let announced = item.getattr("x_value")?;
        let x = if announced.is_none() {
            call(py, "builtins", "int", (0,), None)?
        } else {
            announced
        };
        let targets = item.getattr("targets")?;
        if !x.get_type().is(&py.get_type::<PyInt>())
            || x.lt(0)?
            || !x.eq(call(py, "builtins", "len", (&targets,), None)?)?
        {
            return Err(error());
        }
        let snapshots = get(&ctx, "target_snapshots")?;
        let applied = PySet::empty(py)?;
        for reference in targets.try_iter()? {
            let reference = reference?;
            if reference.is_none() {
                continue;
            }
            if applied.contains(&reference)? {
                return Err(error());
            }
            applied.add(&reference)?;
            let selected = snapshots.call_method1("get", (&reference,))?;

            if !map(&selected)? {
                return Err(error());
            }
            let legal =
                host.call_method1("_target_identity_matches_snapshot", (&reference, &selected))?;
            if !map(&selected)? || !get(&selected, "zone")?.eq("battlefield")? || !truth(&legal)? {
                return Err(error());
            }
        }
        Ok(x)
    }
    #[staticmethod]
    fn validate(value: &Value<'_>) -> PyResult<()> {
        let py = value.py();
        let kind = value.getattr("kind")?;
        if !kind.is_instance(&attr(py, MODEL, "TokenCopyBatchKind")?)? {
            return Err(error(py, "Token copy batch kind and version are closed"));
        }
        let version = match kind_value(value)?.as_str() {
            "announced_opponent_creatures" => 2,
            "announced_hasty_copies" => 3,
            "opposing_permanent_pair" => 10,
            "bounded_opposing_copies" => 9,
            "controller_entered_chosen_tokens" => 4,
            "controller_entered_tokens" => 5,
            "controller_creature_tokens" => 6,
            "opposing_entered_tokens_tapped" => 7,
            "announced_permanent_multicopies" => ANNOUNCED_PERMANENT_MULTICOPY_VERSION,
            _ => 1,
        };
        if !exact_int(&value.getattr("schema_version")?, i64::from(version))? {
            return Err(error(py, "Token copy batch kind and version are closed"));
        }
        Ok(())
    }
    #[staticmethod]
    fn has_scope(spec: &Value<'_>, field: &str) -> PyResult<bool> {
        let value = kind_value(spec)?;
        Ok(match field {
            "announced" => matches!(
                value.as_str(),
                "announced_opponent_creatures"
                    | "announced_hasty_copies"
                    | "opposing_permanent_pair"
                    | "bounded_opposing_copies"
                    | "announced_permanent_multicopies"
            ),
            "entered_chosen" => value == "controller_entered_chosen_tokens",
            "target_player" => value == "target_player_creatures",
            _ => false,
        })
    }
    #[staticmethod]
    fn target_schema<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
        let py = spec.py();
        let scope = kind_value(spec)?;
        if scope == "opposing_permanent_pair" {
            return Ok(fields!(py,"zones"=>PyList::new(py,["battlefield"])?,
                "categories"=>PyList::new(py,["permanent"])?,"count"=>1,
                "controller_relation"=>"opposing_controller")
            .into_any());
        }
        if scope == "bounded_opposing_copies" {
            return Ok(fields!(py,"zones"=>PyList::new(py,["battlefield"])?,
                "categories"=>PyList::new(py,["permanent"])?,"up_to"=>2,
                "types_any"=>PyList::new(py,["creature"])?,"controller_relation"=>"opponent")
            .into_any());
        }
        if scope == "announced_permanent_multicopies" {
            let count = fields!(py,"selection"=>"exact","parameter"=>"x","schema_version"=>1);
            return Ok(fields!(py,"zones"=>PyList::new(py,["battlefield"])?,
                "categories"=>PyList::new(py,["permanent"])?,"count_parameter"=>count)
            .into_any());
        }
        if scope == "target_player_creatures" {
            return Ok(fields!(py,"zones" => PyList::new(py,["player"])?, "categories" => PyList::new(py,["player"])?, "count" => 1,
                "player_relation" => "any").into_any());
        }
        if !matches!(
            scope.as_str(),
            "announced_opponent_creatures" | "announced_hasty_copies"
        ) {
            return Ok(py.None().into_bound(py));
        }
        let schema = fields!(py,"zones" => PyList::new(py,["battlefield"])?, "categories" => PyList::new(py,["permanent"])?,
            "types_any" => PyList::new(py,["creature"])?, "controller_relation" => if scope == "announced_opponent_creatures" { "opponent" } else { "you" });
        if scope == "announced_opponent_creatures" {
            schema.set_item("distinct_controllers", true)?;
            schema.set_item("retain_controller", true)?;
        }
        let selector =
            fields!(py, "selection" => "up_to", "parameter" => "any_number", "schema_version" => 2);
        let predicate = call(
            py,
            "quorune.target_cardinality",
            "AnnouncedTargetCardinality",
            (),
            Some(&selector),
        )?
        .call_method0("to_dict")?;
        schema.set_item("count_parameter", predicate)?;
        Ok(schema.into_any())
    }
    #[staticmethod]
    fn dependencies<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
        let py = spec.py();
        let scope = kind_value(spec)?;
        if scope == "opposing_entered_tokens_tapped" {
            return attr(py, "quorune.rules.opposing_token_copy", "DEPENDENCIES");
        }
        let mut caps = vec![
            attr(py, MODEL, "TOKEN_COPY_BATCH_CAPABILITY")?,
            attr(py, FIXED, "FIXED_TOKEN_COPY_CAPABILITY_ID")?,
        ];
        match scope.as_str() {
            "controller_entered_tokens" => caps.extend([
                attr(py, MODEL, "ENTERED_TOKEN_COPY_BATCH_CAPABILITY")?,
                string(py, "state_query.permanent.public_state_predicate"),
            ]),
            "controller_entered_chosen_tokens" => caps.extend([
                attr(py, MODEL, "CHOSEN_ENTRY_TOKEN_COPY_CAPABILITY")?,
                attr(
                    py,
                    "quorune.entry_designations",
                    "ENTRY_DESIGNATION_CAPABILITY",
                )?,
                string(py, "trigger.effect.fixed_event"),
                string(py, "trigger.placement.apnap"),
            ]),
            "opposing_permanent_pair" | "bounded_opposing_copies" => caps.extend(
                [
                    "target.revalidate_resolution",
                    "continuous.resolution.fixed_keyword_zone_object",
                    "activation.tap_untap_cost.haste",
                    "combat.attack.haste",
                    "trigger.delayed.fixed_object_action",
                    "zone.move.fixed_public_set",
                ]
                .map(|dep| string(py, dep)),
            ),
            "announced_opponent_creatures" | "announced_hasty_copies" => {
                let hastened = scope == "announced_hasty_copies";
                caps.extend([
                    attr(
                        py,
                        MODEL,
                        if hastened {
                            "ANNOUNCED_HASTY_COPY_BATCH_CAPABILITY"
                        } else {
                            "ANNOUNCED_OPPONENT_COPY_BATCH_CAPABILITY"
                        },
                    )?,
                    attr(
                        py,
                        "quorune.target_cardinality",
                        "ANY_NUMBER_TARGET_CAPABILITY",
                    )?,
                ]);
                if hastened {
                    caps.extend(
                        [
                            "target.revalidate_resolution",
                            "activation.tap_untap_cost.haste",
                            "combat.attack.haste",
                            "trigger.delayed.fixed_object_action",
                            "zone.move.fixed_public_set",
                        ]
                        .map(|dep| string(py, dep)),
                    );
                } else {
                    caps.extend([
                        string(py, "target.set.one_per_player"),
                        string(py, "target.revalidate_resolution"),
                    ]);
                }
            }
            "announced_permanent_multicopies" => caps.extend([
                attr(py, MODEL, "ANNOUNCED_PERMANENT_MULTICOPY_CAPABILITY")?,
                string(py, "target.cardinality.mana_announced_x"),
                string(py, "target.revalidate_resolution"),
            ]),
            "target_player_creatures" => caps.push(string(py, "target.revalidate_resolution")),
            _ => (),
        }
        tuple(py, &caps)
    }
    #[staticmethod]
    fn exception<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
        let py = spec.py();
        let scope = kind_value(spec)?;
        let kwargs = if scope == "announced_hasty_copies" {
            fields!(py,"add_keywords" => ("Haste",))
        } else {
            fields!(py,"remove_legendary" => scope == "controller_nontoken_creatures")
        };
        call(py, MODEL, "TokenCopyExceptionSpec", (), Some(&kwargs))
    }
    #[staticmethod]
    fn model_query<'py>(
        spec: &Value<'py>,
        player: &Value<'py>,
        chosen_type: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = spec.py();
        let scope = kind_value(spec)?;
        let query = fields!(py, "zones" => ("battlefield",), "controller" => player);
        match scope.as_str() {
            "controller_entered_chosen_tokens" | "controller_entered_tokens" => {
                if scope == "controller_entered_chosen_tokens" {
                    let owner = "quorune.entry_designations";
                    let kind = attr(py, owner, "EntryDesignationKind")?.getattr("CREATURE_TYPE")?;
                    query.set_item(
                        "subtypes_all",
                        (call(
                            py,
                            owner,
                            "validate_designation",
                            (kind, chosen_type),
                            None,
                        )?,),
                    )?;
                }
                query.set_item("token", true)?;
                query.set_item(
                    "state_predicate",
                    call(
                        py,
                        QUERY,
                        "PermanentStatePredicateSpec",
                        (),
                        Some(&fields!(py,"entered_this_turn" => true)),
                    )?,
                )?;
            }
            "announced_opponent_creatures"
            | "announced_hasty_copies"
            | "opposing_permanent_pair"
            | "bounded_opposing_copies" => {
                return Err(error(
                    py,
                    "Announced copy models require their revalidated target slots",
                ));
            }
            "controller_artifact_creatures" => {
                query.set_item("types_all", ("artifact", "creature"))?
            }
            "controller_tokens" => query.set_item("token", true)?,
            "opposing_entered_tokens_tapped" => {
                return Err(error(
                    py,
                    "Opposing token copies require their original entry snapshots",
                ));
            }
            "controller_creature_tokens" => {
                query.set_item("types_all", ("creature",))?;
                query.set_item("token", true)?;
            }
            _ => {
                query.set_item("types_all", ("creature",))?;
                if scope != "target_player_creatures" {
                    query.set_item("token", false)?;
                }
            }
        }
        call(py, QUERY, "ObjectQuerySpec", (), Some(&query))
    }
    #[staticmethod]
    fn to_effect<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
        copy_effect(spec)
    }
    #[staticmethod]
    fn from_effect<'py>(
        class: &Value<'py>,
        effect: &Value<'py>,
        actor: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        batch_from_effect(class, effect, actor)
    }
    #[staticmethod]
    fn uses_chosen_entry_token_copy(effect: &Value<'_>) -> PyResult<bool> {
        if !map(effect)? {
            return Ok(false);
        }
        let descriptor = get(effect, BATCH)?;
        Ok(map(&descriptor)?
            && (get(&descriptor, "schema_version")?.eq(4)?
                || get(&descriptor, "kind")?.eq("controller_entered_chosen_tokens")?))
    }
}
