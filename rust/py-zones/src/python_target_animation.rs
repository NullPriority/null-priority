//! Ordered target animation over independently admitted incarnations.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList};

use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, dict_copy, exact_int, fields, get, map, string, truth, tuple,
};

const MODEL: &str = "quorune.rules.target_artifact_animation";
const CHARACTERISTIC: &str = "quorune.resolution_characteristic_model";
const CONTINUOUS: &str = "quorune.continuous_effect_model";
const HOST: &str = "quorune.continuous_effect_state";
const FIELD: &str = "target_artifact_animation";
const MANA_FORM: &str = "indefinite_enchantment_mana_value";
const TEMP: &str = "temporary_flying";
const BASE: &str = "temporary_nonvehicle_base";
const INDEFINITE: &str = "indefinite_zero";
const REQUIRED_ARTIFACT_SPELL: &str = "required_artifact_spell";
const TARGET: &str = "$target.0";
const MECHANIC: &str = "fixed-target-artifact-animation";
const CAPABILITY: &str = "continuous.resolution.target_artifact_animation";
const ENCHANTMENT_CAPABILITY: &str =
    "continuous.resolution.target_mana_value_enchantment_animation";

fn error(py: Python<'_>, msg: &str) -> PyErr {
    match attr(py, "quorune.errors", "GameRuleError").and_then(|class| class.call1((msg,))) {
        Ok(value) => PyErr::from_value(value),
        Err(failure) => failure,
    }
}
fn as_frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "quorune.replacement.immutable",
        "FrozenMap",
        (value,),
        None,
    )
}
fn caps<'py>(py: Python<'py>, names: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &names
            .iter()
            .map(|name| string(py, name))
            .collect::<Vec<_>>(),
    )
}
fn ready_schema(py: Python<'_>, enchantment: bool) -> PyResult<Value<'_>> {
    let schema = fields!(py,"zones"=>PyList::new(py,["battlefield"])?,"categories"=>PyList::new(py,["permanent"])?,"count"=>1,
        "types_any"=>PyList::new(py,[if enchantment{"enchantment"}else{"artifact"}])?);
    schema.set_item(
        if enchantment {
            "subtypes_none"
        } else {
            "types_none"
        },
        PyList::new(py, [if enchantment { "aura" } else { "creature" }])?,
    )?;
    schema.set_item("controller_relation", "you")?;
    Ok(schema.into_any())
}
fn step<'py>(view: &Value<'py>, stage: &str) -> PyResult<Value<'py>> {
    let py = view.py();
    let data = fields!(py,"op"=>attr(py,CHARACTERISTIC,"CHARACTERISTIC_OPERATION")?,"card"=>view);
    data.set_item(FIELD, stage)?;
    Ok(data.into_any())
}
fn effects<'py>(py: Python<'py>, flavor: &str) -> PyResult<Value<'py>> {
    let card = string(py, TARGET);
    if flavor == MANA_FORM {
        return tuple(py, &[step(&card, MANA_FORM)?]);
    }
    if matches!(flavor, INDEFINITE | REQUIRED_ARTIFACT_SPELL) {
        let counter = fields!(py,"op"=>"place_counters","card"=>TARGET,"counter"=>"+1/+1","amount"=>4,"source"=>"$source");
        if flavor == REQUIRED_ARTIFACT_SPELL {
            return tuple(py, &[step(&card, INDEFINITE)?, counter.into_any()]);
        }
        let children = PyList::new(py, [step(&card, INDEFINITE)?, counter.into_any()])?;
        let choices = fields!(py,"apply"=>children,"decline"=>PyList::empty(py));
        let apply = fields!(py,"id"=>"apply","label"=>"Animate artifact");
        let decline = fields!(py,"id"=>"decline","label"=>"Leave unchanged");
        let offer = fields!(py,"op"=>"choose_option","player"=>"$controller","target"=>TARGET,"prompt"=>"Animate the target artifact?",
            "options"=>PyList::new(py,[apply,decline])?,"then_by_choice"=>choices);
        return tuple(py, &[offer.into_any()]);
    }
    tuple(py, &[step(&card, TEMP)?, step(&card, BASE)?])
}
fn frozen_shape(items: &Value<'_>, pattern: &Value<'_>) -> PyResult<bool> {
    if items.len()? != pattern.len()? {
        return Ok(false);
    }
    for index in 0..items.len()? {
        if !as_frozen(&items.get_item(index)?)?.eq(as_frozen(&pattern.get_item(index)?)?)? {
            return Ok(false);
        }
    }
    Ok(true)
}
fn shape<'py>(
    items: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<(&'static str, Value<'py>)> {
    let py = items.py();
    if !mechanics.contains(MECHANIC)? || !map(target)? || !exact_int(&get(target, "count")?, 1)? {
        return Ok(("", tuple(py, &[])?));
    }
    let target = as_frozen(target)?;
    let core = [
        CAPABILITY,
        "target.revalidate_resolution",
        "target.permanent.characteristic_predicate",
    ];
    if target.eq(as_frozen(&ready_schema(py, true)?)?)?
        && frozen_shape(items, &effects(py, MANA_FORM)?)?
    {
        let names = [core[0], core[1], core[2], ENCHANTMENT_CAPABILITY];
        return Ok((MANA_FORM, caps(py, &names)?));
    }
    if !target.eq(as_frozen(&ready_schema(py, false)?)?)? {
        return Ok(("", tuple(py, &[])?));
    }
    let mut own = core.to_vec();
    own.push("continuous.resolution.fixed_characteristics_until_end_of_turn");
    if frozen_shape(items, &effects(py, TEMP)?)? {
        own.push("combat.block.flying");
        return Ok((TEMP, caps(py, &own)?));
    }
    if frozen_shape(items, &effects(py, REQUIRED_ARTIFACT_SPELL)?)? {
        own.push("counter.producer.fixed_effect");
        return Ok((REQUIRED_ARTIFACT_SPELL, caps(py, &own)?));
    }
    if frozen_shape(items, &effects(py, INDEFINITE)?)? {
        own.extend([
            "counter.producer.fixed_effect",
            "effect.choice.optional_fixed",
            "trigger.placement.apnap",
            "trigger.effect.fixed_event",
        ]);
        return Ok((INDEFINITE, caps(py, &own)?));
    }
    Ok(("", tuple(py, &[])?))
}
fn schedule(py: Python<'_>) -> PyResult<Value<'_>> {
    let first = fields!(py,"field"=>"player","op"=>"eq","value"=>"$source.controller");
    let second = fields!(py,"field"=>"step","op"=>"eq","value"=>"beginning_combat");
    as_frozen(fields!(py,"all"=>PyList::new(py,[first,second])?).as_any())
}
fn required<'py>(program: &Value<'py>) -> PyResult<(&'static str, Value<'py>)> {
    let py = program.py();
    let items = program.getattr("effects")?;
    let cover = program.getattr("coverage")?;
    let deps = program.getattr("capability_dependencies")?;
    let mut marked = deps.contains(CAPABILITY)?
        || deps.contains(ENCHANTMENT_CAPABILITY)?
        || cover.contains(MECHANIC)?;
    if !marked {
        for item in call(
            py,
            "quorune.rules.effect_shape_walkers",
            "nested_effects",
            (&items,),
            None,
        )?
        .try_iter()?
        {
            if item?.contains(FIELD)? {
                marked = true;
                break;
            }
        }
    }
    if !marked {
        return Ok(("", tuple(py, &[])?));
    }
    let shape = shape(&items, &program.getattr("target_schema")?, &cover)?;
    let event = program.getattr("event")?;
    let condition = program.getattr("event_condition")?;
    let battlefield = program.getattr("active_zone")?.eq("battlefield")?;
    let valid = if matches!(shape.0, TEMP | MANA_FORM) {
        event.eq("activate")? && battlefield && condition.is_none()
    } else if shape.0 == REQUIRED_ARTIFACT_SPELL {
        event.eq("resolve")?
            && program.getattr("active_zone")?.eq("stack")?
            && condition.is_none()
            && !truth(&program.getattr("handlers")?)?
            && program.getattr("cost_schema")?.is_none()
    } else {
        event.eq("step.begin")?
            && battlefield
            && as_frozen(&condition)?.eq(schedule(py)?)?
            && !truth(&program.getattr("handlers")?)?
            && program.getattr("cost_schema")?.is_none()
    };
    if !truth(&shape.1)? || !valid {
        let label = if shape.0 == MANA_FORM {
            "Enchantment animation needs the original legal target and complete ordered ability"
        } else {
            "Artifact animation needs the original legal target and complete ordered ability"
        };
        return Err(PyValueError::new_err(label));
    }
    Ok(shape)
}
fn make_component<'py>(
    py: Python<'py>,
    layer: &str,
    sub: &str,
    op: &str,
    value: &Value<'py>,
    field: Option<&str>,
) -> PyResult<Value<'py>> {
    let layer = attr(py, CONTINUOUS, "Layer")?.getattr(layer)?;
    let opts = PyDict::new(py);
    if let Some(field) = field {
        opts.set_item("field", field)?;
    }
    let change = call(
        py,
        CONTINUOUS,
        "ContinuousOperation",
        (op, value),
        Some(&opts),
    )?;
    call(
        py,
        HOST,
        "ResolutionContinuousComponent",
        (layer, sub, (change,)),
        None,
    )
}
fn components<'py>(stage: &str, amount: &Value<'py>) -> PyResult<Value<'py>> {
    let py = amount.py();
    let additions = if stage == MANA_FORM {
        caps(py, &["Creature"])?
    } else {
        caps(py, &["Artifact", "Creature"])?
    };
    let creature = make_component(py, "TYPE", "4", "add_types", &additions, Some("card_types"))?;
    if stage == TEMP {
        let flying = make_component(
            py,
            "ABILITY",
            "6",
            "add_ability",
            &string(py, "Flying"),
            None,
        )?;
        return tuple(py, &[creature, flying]);
    }
    let pair = tuple(py, &[amount.clone(), amount.clone()])?;
    let stats = make_component(
        py,
        "POWER_TOUGHNESS",
        "7b",
        "set_power_toughness",
        &pair,
        None,
    )?;
    if matches!(stage, INDEFINITE | MANA_FORM) {
        tuple(py, &[creature, stats])
    } else {
        tuple(py, &[stats])
    }
}

fn apply<'py>(
    host: &Value<'py>,
    effect: &Value<'py>,
    actor: &Value<'py>,
    reason: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let identity = attr(py, HOST, "ResolutionEffectSource")?
        .call_method1("from_effect", (effect,))
        .map_err(|cause| {
            if !cause.is_instance_of::<PyValueError>(py) {
                return cause;
            }
            let failure = error(py, &cause.to_string());
            failure.set_cause(py, Some(cause));
            failure
        })?;
    let targets = host.getattr("state")?.getattr("stack")?;
    let stack = identity.getattr("stack_ref")?;
    let mut item = py.None().into_bound(py);
    for row in targets.try_iter()? {
        let row = row?;
        if row.getattr("ref")?.eq(&stack)? {
            item = row;
            break;
        }
    }
    let stage: String = get(effect, FIELD)?.extract().unwrap_or_default();
    let target = get(effect, "card")?;
    let instruction = dict_copy(effect)?;
    for key in ["_runtime_source", "reason"] {
        instruction.call_method1("pop", (key, py.None()))?;
    }
    let title = if stage == MANA_FORM {
        "Mana-value enchantment animation requires its original resolving ability and target"
    } else {
        "Artifact animation is limited to its own resolving ability and original target"
    };
    if item.is_none()
        || !item.getattr("controller")?.eq(actor)?
        || !item.getattr("targets")?.contains(&target)?
    {
        return Err(error(py, title));
    }
    let context = item.getattr("context")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if program.is_none()
        || !get(&context, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&context, "targets_revalidated")?.is(&PyBool::new(py, true))
        || !instruction.eq(step(&target, &stage)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
    {
        return Err(error(py, title));
    }
    let (original, authority) = required(&program)?;
    if !truth(&authority)? || !(original == stage || (original == TEMP && stage == BASE)) {
        return Err(error(py, title));
    }
    let snapshots = get(&context, "target_snapshots")?;
    let snapshot = if map(&snapshots)? {
        snapshots.call_method1("get", (&target,))?
    } else {
        py.None().into_bound(py)
    };
    let legal = map(&snapshot)?
        && truth(&call(
            py,
            "quorune.selection.target_query",
            "target_identity_matches_snapshot",
            (host, &target, snapshot),
            None,
        )?)?;
    if !legal {
        return Ok(PyList::empty(py).into_any());
    }
    let actor_scope = pyo3::types::PySet::new(py, ["battlefield"])?;
    let card = host.call_method(
        "_resolve_object",
        (actor, &target),
        Some(&fields!(py,"zones"=>actor_scope)),
    )?;
    if truth(&card.getattr("phased_out")?)? {
        return Ok(PyList::empty(py).into_any());
    }
    let facts = host.call_method1("_effective_type_parts", (&card,))?;
    let types = facts.get_item(0)?;
    let subtypes = facts.get_item(1)?;
    if stage == BASE {
        if subtypes.contains("vehicle")? {
            return Ok(PyList::empty(py).into_any());
        }
    } else if stage == MANA_FORM {
        if !card.getattr("controller")?.eq(actor)?
            || !types.contains("enchantment")?
            || subtypes.contains("aura")?
        {
            return Ok(PyList::empty(py).into_any());
        }
    } else if !card.getattr("controller")?.eq(actor)?
        || !types.contains("artifact")?
        || types.contains("creature")?
    {
        return Ok(PyList::empty(py).into_any());
    }
    let amount = if stage == MANA_FORM {
        let public = host.call_method1("_effective_card_data", (&card,))?;
        call(
            py,
            "quorune.public_quantity_reductions",
            "public_mana_value",
            (public,),
            None,
        )
        .map_err(|cause| {
            if !cause.is_instance_of::<PyValueError>(py) {
                return cause;
            }
            let failure = error(py, &cause.to_string());
            failure.set_cause(py, Some(cause));
            failure
        })?
    } else {
        (if stage == INDEFINITE { 0i32 } else { 1 })
            .into_pyobject(py)?
            .into_any()
    };
    let lifetime = if matches!(stage.as_str(), INDEFINITE | MANA_FORM) {
        "ZONE_OBJECT"
    } else {
        "UNTIL_END_OF_TURN"
    };
    let duration = attr(py, CONTINUOUS, "ContinuousEffectDuration")?.getattr(lifetime)?;
    let scopes = fields!(py,"source"=>identity,"targets"=>(&card,),"components"=>components(&stage,&amount)?,"duration"=>duration);
    call(
        py,
        HOST,
        "create_resolution_continuous_effect_components",
        (host,),
        Some(&scopes),
    )?;
    let id = card.getattr("ref")?;
    let domain = if stage == MANA_FORM {
        "enchantment"
    } else {
        "artifact"
    };
    let details = fields!(py,"object"=>&id,"reason"=>reason);
    host.call_method("_log",(actor,"permanent.characteristics",format!("Changed the {domain} characteristics of {}.",id.str()?),details),
        Some(&fields!(py,"importance"=>1,"changed_objects"=>PyList::new(py,[card.getattr("object_id")?])?)))?;
    Ok(PyList::new(py, [id])?.into_any())
}

#[pyclass]
pub(crate) struct TargetAnimation;

#[pymethods]
impl TargetAnimation {
    #[staticmethod]
    fn gain_control_creature_add_subtype(normalized: &str) -> Option<String> {
        let result = normalized.strip_prefix("gain control of target creature. it becomes ")?;
        result
            .strip_prefix("a ")
            .or_else(|| result.strip_prefix("an "))?
            .strip_suffix(" in addition to its other types.")
            .map(str::to_owned)
    }

    #[staticmethod]
    fn compiled<'py>(py: Python<'py>, stage: &str) -> PyResult<Value<'py>> {
        let name = match stage {
            INDEFINITE => "optional-indefinite-target-artifact-animation-and-counters-v1",
            MANA_FORM => "indefinite-controlled-enchantment-mana-value-animation-v1",
            _ => "temporary-target-artifact-animation-with-vehicle-exception-v1",
        };
        let mut mechanics = vec![MECHANIC, "cr-611-continuous-effects", "cr-115-targets"];
        if stage == INDEFINITE {
            mechanics.push("cr-122-counters");
        } else if stage == TEMP {
            mechanics.push("flying");
        }
        tuple(
            py,
            &[
                string(py, name),
                effects(py, stage)?,
                ready_schema(py, stage == MANA_FORM)?,
                caps(py, &mechanics)?,
            ],
        )
    }
    #[staticmethod]
    fn node_capabilities<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        Ok(shape(effects, target, mechanics)?.1)
    }
    #[staticmethod]
    fn program_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        Ok(required(program)?.1)
    }
    #[staticmethod]
    fn apply<'py>(
        host: &Value<'py>,
        effect: &Value<'py>,
        actor: &Value<'py>,
        reason: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        apply(host, effect, actor, reason)
    }
    #[staticmethod]
    fn compiler_template<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        let folded = string(py, text)
            .call_method0("casefold")?
            .call_method1("replace", ("’", "'"))?;
        let text: String = string(py, " ")
            .call_method1("join", (folded.call_method0("split")?,))?
            .extract()?;
        let stage = match text.as_str() {
            "until end of turn, target noncreature artifact you control becomes an artifact creature and gains flying. if it's not a vehicle, it has base power and toughness 1/1 until end of turn." => {
                TEMP
            }
            "you may have target noncreature artifact you control become a 0/0 artifact creature. if you do, put four +1/+1 counters on it." => {
                INDEFINITE
            }
            "target non-aura enchantment you control becomes a creature in addition to its other types and has base power and base toughness each equal to its mana value."
            | "target non-aura enchantment you control becomes a creature in addition to its other types with base power and toughness each equal to its mana value." => {
                MANA_FORM
            }
            _ => return Ok(None),
        };
        Ok(Some(Self::compiled(py, stage)?))
    }
    #[staticmethod]
    fn compiler_gate<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mechanics: &Value<'py>,
        zone: &Value<'py>,
        registry: &Value<'py>,
        profile: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = effects.py();
        if !mechanics.contains(MECHANIC)? {
            return Ok(py.None().into_bound(py));
        }
        let rule = shape(effects, schema, mechanics)?.1;
        let owner = "quorune.compiler.dependency_gate";
        if !truth(&rule)? || !zone.eq("battlefield")? {
            let blocker = string(py, &format!("capability:{CAPABILITY}"));
            return call(
                py,
                owner,
                "DependencyGate",
                (),
                Some(&fields!(py,"blockers"=>(blocker,))),
            );
        }
        call(
            py,
            owner,
            "explicit_capabilities_gate",
            (rule,),
            Some(&fields!(py,"capability_registry"=>registry,"capability_profile"=>profile)),
        )
    }
}
