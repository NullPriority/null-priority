//! Scope and projection of an announced mana-value target before ordinary authority checks.

use crate::python_announced_graveyard_animation::AnnouncedGraveyardAnimation as Animated;
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, fields, get, map, string, truth, tuple, values,
};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PySet};

const OWNER: &str = "quorune.rules.announced_mana_value_target";
const LIMIT: &str = "announced_mana_value_limit";
const ENERGY: &str = "quorune.rules.announced_energy_reanimation";
const COUNTER: &str = "quorune.rules.named_counter_bounce";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Scope {
    Cast,
    CastEqual,
    CastCreatureEqual,
    CastSpellEqual,
    OwnCreature,
    Distinct,
    ActivationArtifact,
    ActivationArtifactOrCreature,
    ActivationNonblackCreature,
    ActivationGraveyard,
    Saga,
    Energy,
    Named,
    Animation,
}
impl Scope {
    fn constant(self) -> &'static str {
        match self {
            Self::Cast => "_CAST_X_LIMIT",
            Self::CastEqual => "_CAST_X_RETURN_EQUAL",
            Self::CastCreatureEqual => "_CAST_X_CREATURE_RETURN_EQUAL",
            Self::CastSpellEqual => "_CAST_X_SPELL_EQUAL",
            Self::OwnCreature => "_OWN_GRAVEYARD_X_LIMIT",
            Self::Distinct => "_DISTINCT_OWN_GRAVEYARD_X_LIMIT",
            Self::ActivationArtifact => "_ACTIVATION_X_EQUAL",
            Self::ActivationArtifactOrCreature => "_ACTIVATION_ARTIFACT_OR_CREATURE_X_EQUAL",
            Self::ActivationNonblackCreature => "_ACTIVATION_NONBLACK_CREATURE_X_EQUAL",
            Self::ActivationGraveyard => "_ACTIVATION_GRAVEYARD_X_LIMIT",
            Self::Saga => "_ACTIVATION_SAGA_X_EQUAL",
            Self::Energy => "ENERGY_REANIMATION_X_EQUAL",
            Self::Named => "_NAMED_COUNTER_CREATURE_LIMIT",
            Self::Animation => "ANIMATION_LIMIT",
        }
    }
    fn cast_equality(self) -> bool {
        matches!(
            self,
            Self::CastEqual | Self::CastCreatureEqual | Self::CastSpellEqual
        )
    }

    fn activation(self) -> bool {
        matches!(
            self,
            Self::ActivationArtifact
                | Self::ActivationArtifactOrCreature
                | Self::ActivationNonblackCreature
                | Self::ActivationGraveyard
                | Self::Saga
                | Self::Energy
                | Self::Named
        )
    }
    fn price(self) -> (&'static str, &'static str, bool) {
        match self {
            Self::Named => (COUNTER, "exact_named_counter_bounce_price", false),
            Self::Energy => (ENERGY, "exact_energy_reanimation_price", true),
            Self::Saga => (OWNER, "exact_saga_return_x_activation_price", true),
            Self::ActivationNonblackCreature => {
                (OWNER, "exact_nonblack_creature_destruction_price", false)
            }
            Self::ActivationGraveyard => (OWNER, "exact_land_return_x_activation_price", true),
            _ => (OWNER, "exact_artifact_destruction_price", false),
        }
    }
}
const SCOPES: [Scope; 14] = [
    Scope::Cast,
    Scope::CastEqual,
    Scope::CastCreatureEqual,
    Scope::CastSpellEqual,
    Scope::OwnCreature,
    Scope::Distinct,
    Scope::ActivationArtifact,
    Scope::ActivationArtifactOrCreature,
    Scope::ActivationNonblackCreature,
    Scope::ActivationGraveyard,
    Scope::Saga,
    Scope::Energy,
    Scope::Named,
    Scope::Animation,
];

fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn own<'py>(py: Python<'py>, field: &str) -> PyResult<Value<'py>> {
    attr(py, OWNER, field)
}
fn int(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
fn equal(left: &Value<'_>, right: &Value<'_>) -> PyResult<bool> {
    let thawed = call(
        left.py(),
        "quorune.replacement.immutable",
        "thaw_value",
        (left,),
        None,
    )?;
    thawed.eq(right)
}
fn copy<'py>(value: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    let cloned = call(value.py(), "copy", "deepcopy", (dict_copy(value)?,), None)?;
    Ok(cloned.cast_into::<PyDict>()?)
}
fn intent_scope(schema: &Value<'_>) -> PyResult<Option<Scope>> {
    if !map(schema)? {
        return Ok(None);
    }
    let marker = get(schema, LIMIT)?;
    if !map(&marker)? || !int(&get(&marker, "schema_version")?) {
        return Ok(None);
    }
    let py = schema.py();
    for scope in SCOPES {
        let expected = if scope == Scope::Animation {
            Animated::schema(py)?.get_item(LIMIT)?
        } else {
            own(py, scope.constant())?
        };
        if dict_copy(&marker)?.as_any().eq(expected)? {
            return Ok(Some(scope));
        }
    }
    Ok(None)
}

fn identical_price(value: &Value<'_>, name: &str) -> PyResult<bool> {
    let py = value.py();
    let value = call(
        py,
        "quorune.replacement.immutable",
        "thaw_value",
        (value,),
        None,
    )?;
    if !value.is_instance_of::<PyDict>() {
        return Ok(false);
    }
    let template = if name == "nonblack_creature" {
        "_NONBLACK_CREATURE_DESTROY_PRICE"
    } else {
        "_ARTIFACT_DESTROY_PRICE"
    };
    let expected = copy(&own(py, template)?)?;
    if !matches!(name, "artifact" | "nonblack_creature") {
        let timing = value.call_method1("pop", ("public_activation", py.None()))?;
        if !timing.is_none() {
            let owner = "quorune.activation_condition_model";
            let descriptor = attr(py, owner, "PublicActivationTiming")?.getattr("SORCERY")?;
            let found = call(
                py,
                owner,
                "public_activation_descriptor",
                (descriptor,),
                None,
            )?;
            if !timing.eq(found)? || !int(&get(&timing, "schema_version")?) {
                return Ok(false);
            }
        }
        let mana = PyDict::new(py);
        for symbol in ["GENERIC", "W", "U", "B", "R", "G", "C"] {
            mana.set_item(
                symbol,
                if name == "saga" || symbol != "W" {
                    0
                } else {
                    1
                },
            )?;
        }
        expected.set_item("mana", &mana)?;
        expected.set_item("announced_x_symbols", 1)?;
        if name == "saga" {
            expected.set_item("text", "{X}, {T}")?;
            expected.set_item("tap_source", true)?;
            expected.set_item("choices", pyo3::types::PyList::empty(py))?;
        } else {
            let owner = "quorune.activation_x";
            let cost = call(py, owner, "controlled_land_return_x_choice", (), None)?
                .call_method0("compact")?;
            expected.set_item("text", attr(py, owner, "CONTROLLED_LAND_RETURN_X_COST")?)?;
            expected.set_item("choices", pyo3::types::PyList::new(py, [cost])?)?;
        }
    }
    if !value.eq(&expected)? {
        return Ok(false);
    }
    for (key, expected) in expected.iter() {
        if !value.get_item(key)?.get_type().is(&expected.get_type()) {
            return Ok(false);
        }
    }
    for amount in value.get_item("mana")?.call_method0("values")?.try_iter()? {
        if !int(&amount?) {
            return Ok(false);
        }
    }
    Ok(true)
}

fn named_schema(py: Python<'_>) -> PyResult<Value<'_>> {
    let target = call(
        py,
        "quorune.compiler.direct_target",
        "permanent_target_schema",
        (),
        Some(&fields!(py,"types_any"=>("creature",))),
    )?;
    target.set_item(
        LIMIT,
        dict_copy(&own(py, "_NAMED_COUNTER_CREATURE_LIMIT")?)?,
    )?;
    Ok(target)
}

fn saga_schema<'py>(py: Python<'py>, x: &Value<'py>) -> PyResult<Value<'py>> {
    // The Python runtime class owns the legacy Saga descriptor and its stable wire.
    call(
        py,
        "quorune.rules.reanimation_followup",
        "saga_reanimation_target_schema",
        (x,),
        None,
    )
}

fn bound<'py>(schema: &Value<'py>, x: &Value<'py>, activation: bool) -> PyResult<Value<'py>> {
    let py = schema.py();
    let result = copy(schema)?;
    if !result.contains(LIMIT)? {
        return Ok(result.into_any());
    }
    let base = || invalid("Invalid announced X mana-value target");
    let Some(scope) = intent_scope(schema)? else {
        return Err(base());
    };
    if scope.activation() != activation || !int(x) || x.lt(0)? {
        return Err(base());
    }
    if scope == Scope::Animation {
        return Animated::bind(schema, x);
    }
    result.del_item(LIMIT)?;
    for field in [
        "mana_value",
        "mana_value_min",
        "mana_value_max",
        "mana_value_equal",
        "groups",
        "modes",
        "count_parameter",
    ] {
        if result.contains(field)? {
            return Err(base());
        }
    }
    let has_single =
        || -> PyResult<bool> { Ok(result.get_item("count")?.is_some_and(|x| int(&x))) };
    match scope {
        Scope::Named => {
            if !equal(schema, &named_schema(py)?)? || !has_single()? {
                return Err(invalid(
                    "A named-counter X requires exactly one battlefield creature",
                ));
            }
            result.set_item("mana_value_max", x)?;
            return Ok(result.into_any());
        }
        Scope::Energy => {
            if !equal(
                result.as_any(),
                &call(py, ENERGY, "energy_reanimation_target_scope", (), None)?,
            )? || !has_single()?
            {
                return Err(invalid(
                    "Energy X requires exactly one creature card in the activating player's graveyard",
                ));
            }
            result.set_item("mana_value", x)?;
            return Ok(result.into_any());
        }
        Scope::Saga => {
            let declared = unbound_saga(py)?;
            if !equal(schema, &declared)? || !has_single()? {
                return Err(invalid(
                    "Announced activation X requires one original Saga in the controller's graveyard",
                ));
            }
            return saga_schema(py, x);
        }
        Scope::CastSpellEqual => {
            let expected = fields!(py, "zones"=>vec!["stack"],"categories"=>vec!["spell"],
                                   "source_exclusion"=>true, "count"=>1);
            if !equal(result.as_any(), expected.as_any())?
                || !has_single()?
                || !get(result.as_any(), "source_exclusion")?.is(&PyBool::new(py, true))
            {
                return Err(invalid(
                    "Announced spell equality requires one other stack spell",
                ));
            }
            result.set_item("mana_value", x)?;
            return Ok(result.into_any());
        }
        Scope::CastEqual
        | Scope::CastCreatureEqual
        | Scope::ActivationArtifact
        | Scope::ActivationNonblackCreature
        | Scope::ActivationArtifactOrCreature => {
            let direct = "quorune.compiler.direct_target";
            let expected = if scope == Scope::CastEqual {
                call(
                    py,
                    direct,
                    "permanent_target_schema",
                    (),
                    Some(&fields!(py,"types_none"=>("land",))),
                )?
            } else if scope == Scope::CastCreatureEqual {
                call(
                    py,
                    direct,
                    "permanent_target_schema",
                    (),
                    Some(&fields!(py,"types_any"=>("creature",))),
                )?
            } else if scope == Scope::ActivationNonblackCreature {
                call(
                    py,
                    direct,
                    "DirectPermanentTargetSpec",
                    (),
                    Some(&fields!(py,"types_any"=>("creature",),"colors_none"=>("B",))),
                )?
                .call_method0("to_target_schema")?
            } else if scope == Scope::ActivationArtifactOrCreature {
                call(
                    py,
                    direct,
                    "DirectPermanentTargetSpec",
                    (),
                    Some(&fields!(py,"types_any"=>("artifact","creature"))),
                )?
                .call_method0("to_target_schema")?
            } else {
                call(
                    py,
                    direct,
                    "DirectPermanentTargetSpec",
                    (),
                    Some(&fields!(py,"types_any"=>("artifact",),
                    "types_none"=>("creature",))),
                )?
                .call_method0("to_target_schema")?
            };
            if !equal(result.as_any(), &expected)? || !has_single()? {
                return Err(invalid(if scope == Scope::CastEqual {
                    "Announced cast equality requires exactly one nonland permanent"
                } else if scope == Scope::CastCreatureEqual {
                    "Announced cast equality requires exactly one creature"
                } else if scope == Scope::ActivationArtifactOrCreature {
                    "Announced activation X requires one artifact or creature"
                } else if scope == Scope::ActivationNonblackCreature {
                    "Announced activation X requires one nonblack creature"
                } else {
                    "Announced activation X requires one noncreature artifact"
                }));
            }
            result.set_item("mana_value", x)?;
            return Ok(result.into_any());
        }
        Scope::Distinct => {
            if !equal(result.as_any(), &own(py, "_OWN_GRAVEYARD_CREATURE_GROUP")?)? {
                return Err(invalid(
                    "Distinct announced values require the original own-graveyard creature group",
                ));
            }
            result.set_item("mana_value_max", x)?;
            result.set_item("up_to", call(py, "operator", "add", (x, 1), None)?)?;
            result.set_item("distinct_mana_values", true)?;
            return Ok(result.into_any());
        }
        _ => (),
    }
    result.set_item("mana_value_max", x)?;
    let plan = call(
        py,
        "quorune.targets",
        "target_plan",
        (&result, tuple(py, &[])?),
        Some(&fields!(py,"require_modes"=>false)),
    )?;
    let groups = plan.getattr("groups")?;
    if groups.len()? != 1 {
        return Err(invalid("Announced mana-value limit requires one target"));
    }
    let group = groups.get_item(0)?;
    if !group.getattr("min_targets")?.eq(1)? || !group.getattr("max_targets")?.eq(1)? {
        return Err(invalid(
            "Announced mana-value limit requires exactly one mandatory target",
        ));
    }
    if matches!(scope, Scope::OwnCreature | Scope::ActivationGraveyard) {
        let types = if scope == Scope::OwnCreature {
            tuple(py, &[string(py, "creature")])?
        } else {
            tuple(py, &[string(py, "artifact"), string(py, "enchantment")])?
        };
        if !exact_fields(
            result.as_any(),
            &[
                "zones",
                "categories",
                "count",
                "owner_relation",
                "types_any",
                "mana_value_max",
            ],
        )? || !has_single()?
            || !group.getattr("zones")?.eq(("graveyard",))?
            || !group.getattr("categories")?.eq(("card",))?
            || !group.getattr("owner_relation")?.eq("you")?
            || !group.getattr("types_any")?.eq(types)?
        {
            return Err(invalid(
                "The announced upper bound requires its exact owned graveyard target",
            ));
        }
    } else if !group.getattr("zones")?.eq(("battlefield",))?
        || !group.getattr("categories")?.eq(("permanent",))?
    {
        return Err(invalid(
            "Announced mana-value limit requires a permanent target",
        ));
    }
    Ok(result.into_any())
}

fn make_int(py: Python<'_>, x: i64) -> PyResult<Value<'_>> {
    call(py, "builtins", "int", (x,), None)
}
fn unbound_saga(py: Python<'_>) -> PyResult<Value<'_>> {
    let schema = saga_schema(py, &make_int(py, 0)?)?;
    schema.del_item("mana_value")?;
    schema.set_item(LIMIT, dict_copy(&own(py, "_ACTIVATION_SAGA_X_EQUAL")?)?)?;
    Ok(schema)
}

fn declare<'py>(fixed: &Value<'py>, scope: Scope) -> PyResult<Value<'py>> {
    let py = fixed.py();
    let declared = copy(fixed)?;
    let field = if scope == Scope::ActivationArtifact
        || scope == Scope::ActivationArtifactOrCreature
        || scope == Scope::ActivationNonblackCreature
        || scope.cast_equality()
    {
        "mana_value"
    } else {
        "mana_value_max"
    };
    let sample = declared.call_method1("pop", (field, py.None()))?;
    if !scope.cast_equality() && (declared.contains(LIMIT)? || !int(&sample) || sample.lt(0)?) {
        let failure = match scope {
            Scope::ActivationArtifact
            | Scope::ActivationArtifactOrCreature
            | Scope::ActivationNonblackCreature => {
                "Announced activation X needs one exact mana-value target"
            }
            Scope::Cast => "An announced mana-value limit needs a closed fixed upper bound",
            _ => "An announced graveyard limit requires a closed fixed upper bound",
        };
        return Err(invalid(failure));
    }
    declared.set_item(LIMIT, dict_copy(&own(py, scope.constant())?)?)?;
    let check = if scope.cast_equality() {
        make_int(py, 0)?
    } else {
        sample
    };
    bound(declared.as_any(), &check, scope.activation())?;
    Ok(declared.into_any())
}

fn derived_caps<'py>(schema: &Value<'py>) -> PyResult<Value<'py>> {
    let py = schema.py();
    let selected = intent_scope(schema)?;
    let name = match selected {
        Some(Scope::Animation) => {
            return attr(
                py,
                "quorune.rules.announced_graveyard_animation",
                "CAPABILITY",
            );
        }
        Some(Scope::Named) => {
            return attr(
                py,
                "quorune.rules.activation_counter_cost",
                "ANNOUNCED_NAMED_COUNTER_CAPABILITY",
            );
        }
        Some(Scope::CastEqual | Scope::CastCreatureEqual | Scope::CastSpellEqual) => {
            "CAST_X_EQUALITY_CAPABILITY"
        }
        Some(Scope::Distinct) => "DISTINCT_GRAVEYARD_MANA_VALUE_CAPABILITY",
        Some(Scope::ActivationGraveyard | Scope::Saga) => {
            "ACTIVATION_GRAVEYARD_MANA_VALUE_CAPABILITY"
        }
        Some(Scope::Energy) => "ENERGY_REANIMATION_CAPABILITY",
        Some(
            Scope::ActivationArtifact
            | Scope::ActivationArtifactOrCreature
            | Scope::ActivationNonblackCreature,
        ) => "ANNOUNCED_ACTIVATION_X_CAPABILITY",
        Some(Scope::OwnCreature) => "OWN_GRAVEYARD_MANA_VALUE_CAPABILITY",
        _ => "ANNOUNCED_MANA_VALUE_TARGET_CAPABILITY",
    };
    own(py, name)
}

fn distinct_body(py: Python<'_>) -> PyResult<Value<'_>> {
    let selected = call(
        py,
        "quorune.target_cardinality",
        "selected_target_count_descriptor",
        (),
        None,
    )?;
    Ok(fields!(py,"op"=>"reanimate_targets","cards"=>"$targets","maximum_targets"=>selected,
        "announced_target_count"=>true,"schema_version"=>2,"battlefield_controller"=>"actor","battlefield_tapped"=>false).into_any())
}
fn distinct_schema(py: Python<'_>) -> PyResult<Value<'_>> {
    let schema = copy(&own(py, "_OWN_GRAVEYARD_CREATURE_GROUP")?)?;
    schema.set_item(
        LIMIT,
        dict_copy(&own(py, "_DISTINCT_OWN_GRAVEYARD_X_LIMIT")?)?,
    )?;
    Ok(schema.into_any())
}
fn call_node<'py>(
    module: &str,
    name: &str,
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    call(
        py,
        module,
        name,
        (),
        Some(&fields!(py,"effects"=>effects,"target_schema"=>target,"mechanic_ids"=>mechanics)),
    )
}
fn projected_pair<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &Value<'py>,
    scope: Scope,
) -> PyResult<(Value<'py>, Value<'py>)> {
    let py = schema.py();
    if scope == Scope::Animation {
        let valid = Animated::node(effects, schema, mechanics)?;
        if !truth(&valid)? {
            return Err(invalid(
                "Animated reanimation needs its original closed X-bound set",
            ));
        }
        let target = fields!(py,"zones"=>pyo3::types::PyList::new(py,["graveyard"])?,"categories"=>pyo3::types::PyList::new(py,["card"])?,
            "owner_relation"=>"you","types_any"=>pyo3::types::PyList::new(py,["artifact","enchantment"])?,
            "mana_value_max"=>2,"up_to"=>2);
        let normal = fields!(py,"op"=>"reanimate_targets","cards"=>"$targets","maximum_targets"=>2,"schema_version"=>1,
            "battlefield_controller"=>"actor","battlefield_tapped"=>false);
        return Ok((normal.into_any(), target.into_any()));
    }
    if effects.len()? != 1 {
        return Err(invalid(
            "Distinct graveyard reanimation requires one set result",
        ));
    }
    let effect = effects.get_item(0)?;
    if !equal(&effect, &distinct_body(py)?)?
        || !int(&effect.get_item("schema_version")?)
        || !effect
            .get_item("announced_target_count")?
            .is(&PyBool::new(py, true))
        || !effect
            .get_item("battlefield_tapped")?
            .is(&PyBool::new(py, false))
    {
        return Err(invalid(
            "Distinct graveyard mana values require their exact announced reanimation result",
        ));
    }
    call(
        py,
        "quorune.target_cardinality",
        "validate_selected_target_count",
        (effect.get_item("maximum_targets")?,),
        None,
    )?;
    let normal = dict_copy(&call(
        py,
        "quorune.replacement.immutable",
        "thaw_value",
        (effect,),
        None,
    )?)?;
    normal.del_item("announced_target_count")?;
    normal.set_item("maximum_targets", 2)?;
    normal.set_item("schema_version", 1)?;
    let target = bound(schema, &make_int(py, 1)?, false)?;
    target.del_item("distinct_mana_values")?;
    let owner = "quorune.rules.fixed_homogeneous_target_set_capability_shapes";
    if !truth(&call_node(
        owner,
        "fixed_homogeneous_target_set_node_capabilities",
        &tuple(py, &[normal.as_any().clone()])?,
        &target,
        mechanics,
    )?)? {
        return Err(invalid(
            "Distinct graveyard reanimation requires its existing simultaneous entry authority",
        ));
    }
    Ok((normal.into_any(), target))
}

fn project_target<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = target.py();
    let scope = intent_scope(target)?.ok_or_else(|| {
        invalid("The announced mana-value target requires one represented result")
    })?;
    if scope == Scope::CastSpellEqual || (scope == Scope::CastCreatureEqual && effects.len()? == 1)
    {
        let projected = bound(target, &make_int(py, 0)?, false)?;
        projected.del_item("mana_value")?;
        if scope == Scope::CastCreatureEqual
            && effects.len()? == 1
            && get(&effects.get_item(0)?, "op")?.eq("gain_control")?
        {
            if !truth(&call_node(
                "quorune.rules.control_capability_shapes",
                "fixed_control_node_capabilities",
                effects,
                &projected,
                mechanics,
            )?)? {
                return Err(invalid(
                    "Announced equality requires its original direct target and result",
                ));
            }
            return Ok(projected);
        }
        let (leaf, mechanic) = if scope == Scope::CastSpellEqual {
            (
                fields!(py,"op"=>"counter_stack_target","stack"=>"$target.0"),
                "counter",
            )
        } else {
            (fields!(py,"op"=>"destroy","card"=>"$target.0"), "destroy")
        };
        if effects.len()? != 1
            || !equal(&effects.get_item(0)?, leaf.as_any())?
            || !mechanics.contains(mechanic)?
            || !mechanics.contains("cr-115-targets")?
        {
            return Err(invalid(
                "Announced equality requires its original direct target and result",
            ));
        }
        return Ok(projected);
    }
    if scope == Scope::CastCreatureEqual {
        let projected = bound(target, &make_int(py, 0)?, false)?;
        projected.del_item("mana_value")?;
        let bounce = fields!(py,"op"=>"bounce","card"=>"$target.0");
        if effects.len()? != 2 || !equal(&effects.get_item(0)?, bounce.as_any())? {
            return Err(invalid(
                "Announced creature return requires its original bounce and token result",
            ));
        }
        let creation = effects.get_item(1)?;
        let amount = get(&creation, "quantity")?;
        let expected = call(
            py,
            "quorune.query_effect_amount_model",
            "CastXAmountSpec",
            (),
            None,
        )?
        .call_method0("to_dict")?;
        if !get(&creation, "op")?.eq("create_token")?
            || !get(&creation, "controller")?.eq("$controller")?
            || !int(&get(&amount, "schema_version")?)
            || !equal(&amount, &expected)?
            || !mechanics.contains("declared-effect-amount")?
        {
            return Err(invalid(
                "Announced creature return requires the original X as token quantity",
            ));
        }
        let fixed = dict_copy(&creation)?;
        fixed.set_item("quantity", 2)?;
        let fixed_effects = tuple(py, &[effects.get_item(0)?, fixed.into_any()])?;
        if !truth(&call_node(
            "quorune.rules.fixed_effect_clause_shapes",
            "fixed_effect_clause_sequence_node_capabilities",
            &fixed_effects,
            &projected,
            mechanics,
        )?)? {
            return Err(invalid(
                "Announced creature return requires a closed token recipe",
            ));
        }
        return Ok(projected);
    }
    if scope == Scope::CastEqual {
        let projected = bound(target, &make_int(py, 0)?, false)?;
        projected.del_item("mana_value")?;
        let bounce = fields!(py,"op"=>"bounce","card"=>"$target.0");
        let draw = fields!(py,"op"=>"draw","player"=>"$controller","count"=>1,"private"=>true);
        let expected = pyo3::types::PyList::new(py, [bounce, draw])?.into_any();
        if !equal(effects, &expected)?
            || !int(&effects.get_item(1)?.get_item("count")?)
            || !effects
                .get_item(1)?
                .get_item("private")?
                .is(&PyBool::new(py, true))
            || !truth(&call_node(
                "quorune.rules.fixed_effect_clause_shapes",
                "fixed_effect_clause_sequence_node_capabilities",
                effects,
                &projected,
                mechanics,
            )?)?
        {
            return Err(invalid(
                "Announced cast equality requires its closed return then draw sequence",
            ));
        }
        return Ok(projected);
    }
    if effects.len()? != 1 {
        return Err(invalid(
            "The announced mana-value target requires one represented result",
        ));
    }
    if matches!(scope, Scope::Distinct | Scope::Animation) {
        return Ok(projected_pair(effects, target, mechanics, scope)?.1);
    }
    let item = effects.get_item(0)?;
    let bound = bound(target, &make_int(py, 0)?, scope.activation())?;
    let control_copy = "quorune.rules.announced_x_control_copy";
    if scope == Scope::Cast && truth(&call(py, control_copy, "uses", (&item,), None)?)? {
        if !truth(&call(
            py,
            control_copy,
            "node_capabilities",
            (effects, target, py.None()),
            None,
        )?)? {
            return Err(invalid(
                "Announced creature control requires its exact optional copy result",
            ));
        }
        return Ok(bound);
    }
    let node_shapes = "quorune.rules.node_capability_shapes";
    let reanimation = "quorune.rules.reanimation_capability_shapes";
    let reanimate = fields!(py,"op"=>"reanimate","card"=>"$target.0","controller"=>"$controller","tapped"=>false);
    let owner = match scope {
        Scope::Named => {
            if !item.eq(fields!(py,"op"=>"bounce","card"=>"$target.0"))? {
                return Err(invalid(
                    "Announced named counters require their original creature return",
                ));
            }
            (node_shapes, "targeted_return_to_hand_node_capabilities")
        }
        Scope::Energy => {
            if !item.eq(&reanimate)? || !item.get_item("tapped")?.is(&PyBool::new(py, false)) {
                return Err(invalid(
                    "The announced energy target requires its exact untapped reanimation result",
                ));
            }
            (reanimation, "fixed_target_reanimation_node_capabilities")
        }
        Scope::ActivationArtifact
        | Scope::ActivationArtifactOrCreature
        | Scope::ActivationNonblackCreature => {
            if !item.eq(fields!(py,"op"=>"destroy","card"=>"$target.0"))? {
                return Err(invalid(if scope == Scope::ActivationNonblackCreature {
                    "The announced activation target needs its exact nonblack creature destruction result"
                } else {
                    "The announced activation target needs its exact artifact destruction result"
                }));
            }
            (node_shapes, "targeted_destruction_node_capabilities")
        }
        Scope::OwnCreature | Scope::ActivationGraveyard | Scope::Saga => {
            if scope == Scope::ActivationGraveyard && !dict_copy(&item)?.as_any().eq(&reanimate)? {
                return Err(invalid(
                    "Announced activation X requires its ordinary graveyard return",
                ));
            }
            if scope == Scope::Saga
                && !get(&item, "schema_version")?.eq(attr(
                    py,
                    "quorune.rules.reanimation_followup",
                    "REANIMATION_FINALITY_HASTE_VERSION",
                )?)?
            {
                return Err(invalid(
                    "Announced Saga reanimation requires its finality and haste rider",
                ));
            }
            (reanimation, "fixed_target_reanimation_node_capabilities")
        }
        _ => {
            let op = get(&item, "op")?;
            if op.eq("exile_permanent")? {
                (node_shapes, "targeted_exile_node_capabilities")
            } else if op.eq("gain_control")? {
                (
                    "quorune.rules.control_capability_shapes",
                    "fixed_control_node_capabilities",
                )
            } else {
                return Err(invalid(
                    "The battlefield limit requires its exact displacement result",
                ));
            }
        }
    };
    if !truth(&call_node(owner.0, owner.1, effects, &bound, mechanics)?)? {
        return Err(invalid(
            "The announced mana-value limit requires a closed fixed target result",
        ));
    }
    Ok(bound)
}

fn activation_catalog(program: &Value<'_>, scope: Scope) -> PyResult<bool> {
    let py = program.py();
    let owner = "quorune.semantic_runtime.activated_abilities";
    let handlers = program.getattr("handlers")?;
    if handlers.len()? != 1 {
        return Ok(false);
    }
    let first = handlers.get_item(0)?;
    if !get(&first, "handler_id")?.eq(attr(py, owner, "ACTIVATED_ABILITY_CATALOG_HANDLER_ID")?)?
        || !get(&first, "requires_complete_card_program")?.is(&PyBool::new(py, true))
    {
        return Ok(false);
    }
    let declared = call(
        py,
        owner,
        "activated_abilities_from_descriptors",
        (handlers,),
        None,
    )?;
    if declared.len()? != 1 {
        return Err(invalid(
            "Announced activation requires one cataloged ability",
        ));
    }
    let ability = declared.get_item(0)?;
    let (price_owner, price_function, sorcery) = scope.price();
    let found = ability
        .getattr("sorcery_speed")?
        .is(&PyBool::new(py, sorcery));
    let target = program.getattr("target_schema")?;
    let expected = call(
        py,
        "quorune.replacement.immutable",
        "thaw_value",
        (target,),
        None,
    )?;
    if !ability.getattr("zones")?.eq(("battlefield",))?
        || truth(&ability.getattr("mana_ability")?)?
        || !found
        || truth(&ability.getattr("activation_conditions")?)?
        || !ability
            .getattr("builtin_semantic_key")?
            .eq(program.getattr("key")?)?
        || !ability
            .getattr("generic_reduction_per_legendary_creature")?
            .eq(0)?
        || truth(&ability.getattr("library_search_types")?)?
        || !equal(&ability.getattr("target_schema")?, &expected)?
    {
        return Ok(false);
    }
    let price = call(
        py,
        "quorune.compiler.activated_costs",
        "activated_ability_cost",
        (&ability,),
        None,
    )?;
    truth(&call(py, price_owner, price_function, (price,), None)?)
}

fn project_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let schema = program.getattr("target_schema")?;
    let scope = intent_scope(&schema)?.ok_or_else(|| {
        invalid("The announced mana-value target requires one represented result")
    })?;
    let key = program.getattr("ability_id")?;
    let zone = program.getattr("active_zone")?;
    let event = program.getattr("event")?;
    if scope.activation() {
        let (owner, price, _) = scope.price();
        if !event.eq("activate")?
            || !zone.eq("battlefield")?
            || !truth(&key.call_method1("startswith", ("ability:",))?)?
            || !activation_catalog(program, scope)?
            || !program.getattr("event_condition")?.is_none()
            || !program.getattr("destination")?.is_none()
            || !truth(&call(
                py,
                owner,
                price,
                (program.getattr("cost_schema")?,),
                None,
            )?)?
        {
            return Err(invalid(
                "Announced activation targets require their exact ordinary battlefield price",
            ));
        }
    } else if !event.eq("resolve")?
        || !zone.eq("stack")?
        || !truth(&key.call_method1("startswith", ("spell:",))?)?
    {
        return Err(invalid(
            "Announced mana-value targets require a resolving spell",
        ));
    }
    if matches!(
        scope,
        Scope::Animation | Scope::CastCreatureEqual | Scope::CastSpellEqual
    ) && (!program.getattr("event_condition")?.is_none()
        || truth(&program.getattr("handlers")?)?
        || !program.getattr("cost_schema")?.is_none())
    {
        return Err(invalid(if scope == Scope::Animation {
            "Animated reanimation requires its original ordinary resolving spell body"
        } else {
            "Announced creature return requires its original ordinary resolving spell body"
        }));
    }
    let effects = program.getattr("effects")?;
    let coverage = program.getattr("coverage")?;
    let control_copy = "quorune.rules.announced_x_control_copy";
    if scope == Scope::Cast
        && effects.len()? == 1
        && truth(&call(
            py,
            control_copy,
            "uses",
            (effects.get_item(0)?,),
            None,
        )?)?
    {
        let args = fields!(py,"require_declaration"=>true);
        call(
            py,
            control_copy,
            "runtime_dependencies",
            (program,),
            Some(&args),
        )?;
    }
    let overrides = if matches!(scope, Scope::Distinct | Scope::Animation) {
        let (body, target) = projected_pair(&effects, &schema, &coverage, scope)?;
        fields!(py,"effects"=>pyo3::types::PyList::new(py,[body])?,"target_schema"=>target)
    } else {
        fields!(py,"target_schema"=>project_target(&effects,&schema,&coverage)?)
    };
    call(py, "dataclasses", "replace", (program,), Some(&overrides))
}

fn node<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &Value<'py>,
    price: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    let Some(scope) = intent_scope(schema)? else {
        return tuple(py, &[]);
    };
    if scope.activation() {
        let (module, resolver, _) = scope.price();
        if !truth(&call(py, module, resolver, (price,), None)?)? {
            return tuple(py, &[]);
        }
    }
    let projection = || -> PyResult<(Value<'py>, Value<'py>)> {
        if matches!(scope, Scope::Distinct | Scope::Animation) {
            let (effect, target) = projected_pair(effects, schema, mechanics, scope)?;
            Ok((tuple(py, &[effect])?, target))
        } else {
            Ok((effects.clone(), project_target(effects, schema, mechanics)?))
        }
    };
    let (effects, projected) = match projection() {
        Err(error)
            if error.is_instance_of::<PyValueError>(py)
                || error.is_instance_of::<PyTypeError>(py) =>
        {
            return tuple(py, &[]);
        }
        other => other?,
    };
    let kwargs = fields!(py,"effects"=>effects,"target_schema"=>projected,"cost_schema"=>price,"mechanic_ids"=>mechanics);
    let resolved = values(&call(
        py,
        "quorune.rules.capabilities",
        "capability_dependencies_for_node",
        (),
        Some(&kwargs),
    )?)?;
    let caps = PySet::new(py, resolved)?;
    caps.add(derived_caps(schema)?)?;
    if scope == Scope::Distinct {
        caps.add(attr(
            py,
            "quorune.target_cardinality",
            "ANY_NUMBER_TARGET_CAPABILITY",
        )?)?;
    }
    if scope == Scope::Animation {
        for cap in Animated::capabilities(py)?.try_iter()? {
            caps.add(cap?)?;
        }
    }
    tuple(
        py,
        &values(&call(py, "builtins", "sorted", (caps,), None)?)?,
    )
}

#[pyclass(module = "_np_rules_native")]
pub struct AnnouncedManaValueTargets;
#[pymethods]
impl AnnouncedManaValueTargets {
    #[staticmethod]
    fn has(schema: &Value<'_>) -> PyResult<bool> {
        Ok(map(schema)? && schema.contains(LIMIT)?)
    }
    #[staticmethod]
    fn is_scope(schema: &Value<'_>, name: &str) -> PyResult<bool> {
        Ok(intent_scope(schema)?.is_some_and(|scope| scope.constant() == name))
    }
    #[staticmethod]
    fn activation(schema: &Value<'_>) -> PyResult<bool> {
        Ok(intent_scope(schema)?.is_some_and(Scope::activation))
    }
    #[staticmethod]
    fn exact_price(price: &Value<'_>, name: &str) -> PyResult<bool> {
        identical_price(price, name)
    }
    #[staticmethod]
    fn named_schema(py: Python<'_>) -> PyResult<Value<'_>> {
        named_schema(py)
    }
    #[staticmethod]
    fn saga_schema(py: Python<'_>) -> PyResult<Value<'_>> {
        unbound_saga(py)
    }
    #[staticmethod]
    fn distinct_schema(py: Python<'_>) -> PyResult<Value<'_>> {
        distinct_schema(py)
    }
    #[staticmethod]
    fn distinct_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        distinct_body(py)
    }
    #[staticmethod]
    fn uses_distinct(effect: &Value<'_>) -> PyResult<bool> {
        Ok(get(effect, "op")?.eq("reanimate_targets")? && get(effect, "schema_version")?.eq(2)?)
    }
    #[staticmethod]
    fn bind<'py>(schema: &Value<'py>, x: &Value<'py>, activation: bool) -> PyResult<Value<'py>> {
        bound(schema, x, activation)
    }
    #[staticmethod]
    fn declare<'py>(schema: &Value<'py>, name: &str) -> PyResult<Value<'py>> {
        let scope = SCOPES
            .into_iter()
            .find(|scope| scope.constant() == name)
            .ok_or_else(|| invalid("Unknown announced target scope"))?;
        declare(schema, scope)
    }
    #[staticmethod]
    fn capability<'py>(schema: &Value<'py>) -> PyResult<Value<'py>> {
        derived_caps(schema)
    }
    #[staticmethod]
    fn project_target<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mech: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        project_target(effects, schema, mech)
    }
    #[staticmethod]
    fn project_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        project_program(program)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mech: &Value<'py>,
        price: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        node(effects, schema, mech, price)
    }
}
