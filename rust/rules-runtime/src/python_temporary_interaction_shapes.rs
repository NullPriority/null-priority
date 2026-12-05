//! Independent capability admission for closed temporary target results.

use std::collections::{BTreeSet, HashSet};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyString};

use crate::python_recursion::RecursiveCall;
use crate::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, sequence, string, truth, tuple,
    values,
};
use crate::python_temporary_interactions::{PROTECTION_FIELD, RULES, make_protection_choice};

const FRAGMENTS: &str = "quorune.ability_fragments";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const DIRECT: &str = "quorune.compiler.direct_target";
const TARGET_SHAPES: &str = "quorune.rules.permanent_predicate_capability_shapes";
const TEMP: &str = "temporary-target-interaction";
const TEMP_CAP: &str = "continuous.resolution.temporary_target_interactions";
const FIXED: &str = "continuous.resolution.fixed_characteristics_until_end_of_turn";
const REVALIDATE: &str = "target.revalidate_resolution";
const DEBT: &str = "protection.typed.debt";
const TYPE_CAP: &str = "continuous.resolution.chosen_card_type_target_protection";
const COLOR_MECHANIC: &str = "chosen-color-temporary-target-grants";
const COLOR_CAP: &str = "continuous.resolution.chosen_color_target_grants";
const COLOR_FIELD: &str = "chosen_color_target_grants_version";
const LAND_MECHANIC: &str = "chosen-land-count-target-modifier";
const LAND_CAP: &str = "continuous.resolution.chosen_land_count_target_modifier";
const LAND_FIELD: &str = "chosen_land_count_modifier_version";
const ACTIVATED_COST: &str = "quorune.compiler.activated_costs";

fn error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn shape_error(py: Python<'_>, error: &PyErr) -> bool {
    error.is_instance_of::<PyValueError>(py) || error.is_instance_of::<PyTypeError>(py)
}

fn equal(left: &Value<'_>, right: &Value<'_>) -> PyResult<bool> {
    let class = attr(left.py(), IMMUTABLE, "FrozenMap")?;
    class.call1((left,))?.eq(class.call1((right,))?)
}

fn dependencies<'py>(py: Python<'py>, rows: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &rows.iter().map(|row| string(py, row)).collect::<Vec<_>>(),
    )
}

fn normalize_mechanics(values: &Value<'_>) -> PyResult<BTreeSet<String>> {
    let py = values.py();
    values
        .try_iter()?
        .map(|value| {
            call(py, "builtins", "str", (value?,), None)?
                .call_method0("casefold")?
                .extract()
        })
        .collect()
}

fn includes(mechanics: &BTreeSet<String>, required: &[&str]) -> bool {
    required.iter().all(|kind| mechanics.contains(*kind))
}

fn protection_target<'py>(py: Python<'py>, controller: bool) -> PyResult<Value<'py>> {
    let fields = fields!(py, "types_any" => ("creature",));
    if controller {
        fields.set_item("controller_relation", "you")?;
        fields.set_item("source_exclusion", true)?;
    }
    call(py, DIRECT, "DirectPermanentTargetSpec", (), Some(&fields))?
        .call_method0("to_target_schema")
}

fn append_target_dependencies<'py>(target: &Value<'py>, own: &[&str]) -> PyResult<Value<'py>> {
    let py = target.py();
    let mut all = values(&dependencies(py, own)?)?;
    all.extend(values(&call(
        py,
        TARGET_SHAPES,
        "direct_target_predicate_capabilities",
        (target,),
        None,
    )?)?);
    tuple(py, &all)
}

fn typed_protection_dependencies<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &BTreeSet<String>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if !map(target)?
        || !get(target, "count")?
            .get_type()
            .is(&py.get_type::<PyInt>())
        || !equal(target, &protection_target(py, true)?)?
        || effects.len()? != 1
        || !includes(
            mechanics,
            &[
                TEMP,
                "cr-115-targets",
                "cr-611-continuous-effects",
                "protection",
            ],
        )
    {
        return tuple(py, &[]);
    }
    let effect = effects.get_item(0)?;
    let version = get(&effect, PROTECTION_FIELD)?;
    let colorless = exact_int(&version, 2)?;
    if (!colorless && !exact_int(&version, 1)?)
        || !equal(
            &effect,
            &make_protection_choice(
                &string(py, "$controller"),
                &string(py, "$target.0"),
                colorless,
            )?,
        )?
    {
        return tuple(py, &[]);
    }
    let caps = if colorless {
        vec![TEMP_CAP, FIXED, DEBT, REVALIDATE]
    } else {
        vec![TYPE_CAP, TEMP_CAP, FIXED, DEBT, REVALIDATE]
    };
    append_target_dependencies(target, &caps)
}

fn exact_tap_price(schema: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        schema.py(),
        ACTIVATED_COST,
        "plain_tap_activation_price_is_closed",
        (schema,),
        None,
    )?)
}

fn activation_scope(program: &Value<'_>) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq("activate")?
        && program.getattr("active_zone")?.eq("battlefield")?)
}

fn has_field(effects: &Value<'_>, marker: &str) -> PyResult<bool> {
    for effect in effects.try_iter()? {
        if effect?.contains(marker)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn protection_runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let handlers = program.getattr("handlers")?;
    let effects = program.getattr("effects")?;
    let target = program.getattr("target_schema")?;
    let cost = program.getattr("cost_schema")?;
    let marker = call(
        py,
        "quorune.rules.effect_shape_walkers",
        "contains_nested_key",
        ((&effects, &handlers, &cost, &target), PROTECTION_FIELD),
        None,
    )?;
    if !program
        .getattr("capability_dependencies")?
        .contains(TYPE_CAP)?
        && !truth(&marker)?
    {
        return tuple(py, &[]);
    }
    let required = typed_protection_dependencies(
        &effects,
        &target,
        &normalize_mechanics(&program.getattr("coverage")?)?,
    )?;
    let colorless =
        effects.len()? == 1 && exact_int(&get(&effects.get_item(0)?, PROTECTION_FIELD)?, 2)?;
    let noun = if colorless {
        "color or colorless"
    } else {
        "card-type"
    };
    if !truth(&required)?
        || !activation_scope(program)?
        || !program.getattr("destination")?.is_none()
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || get(&program.getattr("provenance")?, "granted_only")?.is(&PyBool::new(py, true))
        || handlers.len()? != 1
        || !exact_tap_price(&cost)?
    {
        return Err(error(&format!(
            "Chosen {noun} protection requires its tap-only battlefield activation and original target"
        )));
    }
    let descriptor = handlers.get_item(0)?;
    if !get(&descriptor, "schema_version")?
        .get_type()
        .is(&py.get_type::<PyInt>())
    {
        return Err(error(&format!(
            "Chosen {noun} protection requires its original activation catalog"
        )));
    }
    let ability = call(
        py,
        "quorune.semantic_runtime.activated_abilities",
        "ActivatedAbilityCatalogHandler",
        (),
        None,
    )?
    .call_method1("validate", (descriptor,))?;
    let aid = ability.getattr("ability_id")?;
    if !program
        .getattr("ability_id")?
        .eq(format!("ability:{}", aid.str()?))?
        || !ability
            .getattr("builtin_semantic_key")?
            .eq(program.getattr("key")?)?
        || !ability.getattr("zones")?.eq(("battlefield",))?
        || truth(&ability.getattr("mana_ability")?)?
        || truth(&ability.getattr("sorcery_speed")?)?
        || truth(&ability.getattr("activation_conditions")?)?
        || !call(
            py,
            IMMUTABLE,
            "thaw_value",
            (ability.getattr("target_schema")?,),
            None,
        )?
        .eq(call(py, IMMUTABLE, "thaw_value", (target,), None)?)?
        || !exact_tap_price(&call(
            py,
            ACTIVATED_COST,
            "activated_ability_cost",
            (ability,),
            None,
        )?)?
    {
        return Err(error(&format!(
            "Chosen {noun} protection catalog changed its activation or target"
        )));
    }
    Ok(required)
}

fn marked_result_dependencies<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &BTreeSet<String>,
    land: bool,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    let target_value = if truth(target)? {
        target.clone()
    } else {
        PyDict::new(py).into_any()
    };
    if !equal(&target_value, &protection_target(py, !land)?)? || effects.len()? != 1 {
        return tuple(py, &[]);
    }
    let effect = effects.get_item(0)?;
    if land {
        if !includes(
            mechanics,
            &[
                TEMP,
                LAND_MECHANIC,
                "cr-115-targets",
                "cr-611-continuous-effects",
            ],
        ) {
            return tuple(py, &[]);
        }
        return match call(
            py,
            RULES,
            "land_count_sign_payload_dependencies",
            (effect,),
            None,
        ) {
            Ok(required) => Ok(required),
            Err(err) if shape_error(py, &err) => tuple(py, &[]),
            Err(err) => Err(err),
        };
    }
    if !includes(
        mechanics,
        &[
            TEMP,
            COLOR_MECHANIC,
            "cr-115-targets",
            "cr-611-continuous-effects",
            "cr-509-declare-blockers-step",
        ],
    ) || !get(&effect, COLOR_FIELD)?
        .get_type()
        .is(&py.get_type::<PyInt>())
        || !equal(
            &effect,
            &call(py, RULES, "chosen_color_target_grant_effect", (), None)?,
        )?
    {
        return tuple(py, &[]);
    }
    for branch in get(&effect, "then_by_choice")?
        .call_method0("values")?
        .try_iter()?
    {
        match call(
            py,
            "quorune.rules.temporary_ability_grant",
            "decode_temporary_ability_grant",
            (branch?.get_item(0)?,),
            None,
        ) {
            Ok(_) => (),
            Err(err)
                if shape_error(py, &err)
                    || err.is_instance_of::<pyo3::exceptions::PyKeyError>(py) =>
            {
                return tuple(py, &[]);
            }
            Err(err) => return Err(err),
        }
    }
    let hexproof: String = attr(
        py,
        "quorune.qualified_hexproof",
        "QUALIFIED_HEXPROOF_CAPABILITY",
    )?
    .extract()?;
    let blocker: String =
        attr(py, "quorune.fixed_blocker_restrictions", "CAPABILITY")?.extract()?;
    append_target_dependencies(
        target,
        &[
            COLOR_CAP,
            TEMP_CAP,
            &hexproof,
            "damage.result.toxic",
            &blocker,
            "combat.declaration.typed_components",
            "continuous.resolution.declaration_rules_until_end_of_turn",
            FIXED,
            REVALIDATE,
        ],
    )
}

fn class_condition_ok(value: &Value<'_>) -> PyResult<bool> {
    if value.is_none() {
        return Ok(true);
    }
    if !map(value)? {
        return Ok(false);
    }
    let py = value.py();
    match attr(py, RULES, "TargetConditionSpec")?.call_method1("from_dict", (value,)) {
        Ok(_) => Ok(true),
        Err(err) if shape_error(py, &err) => Ok(false),
        Err(err) => Err(err),
    }
}

fn decode_protection<'py>(value: &Value<'py>) -> PyResult<Option<Value<'py>>> {
    if !map(value)? {
        return Ok(None);
    }
    let py = value.py();
    let class = attr(py, FRAGMENTS, "ProtectionSpec")?;
    match call(py, FRAGMENTS, "ability_fragment_from_dict", (value,), None) {
        Ok(decoded) if decoded.is_instance(&class)? => Ok(Some(decoded)),
        Ok(_) => Ok(None),
        Err(err) if shape_error(py, &err) => Ok(None),
        Err(err) => Err(err),
    }
}

fn closed_keywords(py: Python<'_>) -> PyResult<BTreeSet<String>> {
    let values = attr(
        py,
        "quorune.compiler.fixed_target_effect_sequences",
        "TEMPORARY_TARGET_CHARACTERISTIC_KEYWORDS",
    )?;
    let mut names = values
        .try_iter()?
        .map(|value| value?.call_method0("title")?.extract())
        .collect::<PyResult<BTreeSet<String>>>()?;
    names.insert("Protection".into());
    Ok(names)
}

fn normal_choice<'py>(
    effect: &Value<'py>,
    target: &Value<'py>,
    mechanics: &BTreeSet<String>,
    keywords: &BTreeSet<String>,
) -> PyResult<Option<BTreeSet<String>>> {
    let py = effect.py();
    let options = get(effect, "options")?;
    let branches = get(effect, "then_by_choice")?;
    let prompt = get(effect, "prompt")?;
    let player = get(effect, "player")?;
    if !exact_fields(
        effect,
        &["op", "player", "prompt", "options", "then_by_choice"],
    )? || (!player.eq("$controller")? && !player.eq("$target.current_controller.0")?)
        || !sequence(&options)
        || !map(&branches)?
        || !prompt.is_instance_of::<PyString>()
        || !truth(&prompt)?
    {
        return Ok(None);
    }
    let mut ids = BTreeSet::new();
    for option in options.try_iter()? {
        let option = option?;
        if !map(&option)? || !exact_fields(&option, &["id", "label"])? {
            return Ok(None);
        }
        let label = get(&option, "label")?;
        let id = get(&option, "id")?;
        if !label.get_type().is(&py.get_type::<PyString>())
            || !truth(&label)?
            || !id.get_type().is(&py.get_type::<PyString>())
            || !ids.insert(id.extract::<String>()?)
        {
            return Ok(None);
        }
    }
    if ids.len() != branches.len()? {
        return Ok(None);
    }
    let color_ids: BTreeSet<_> = ["W", "U", "B", "R", "G"]
        .iter()
        .map(|s| s.to_string())
        .collect();
    if ids != color_ids
        && (ids.len() != 2
            || !ids
                .iter()
                .all(|id| id != "Protection" && keywords.contains(id)))
    {
        return Ok(None);
    }
    if ids.len() == 2 && !player.eq("$controller")? {
        return Ok(None);
    }
    let mut dependencies = BTreeSet::new();
    for id in ids {
        if !branches.contains(&id)? {
            return Ok(None);
        }
        let branch = branches.get_item(&id)?;
        if !sequence(&branch) || branch.len()? != 1 {
            return Ok(None);
        }
        let grant = branch.get_item(0)?;
        let color = "WUBRG".contains(id.as_str());
        if !map(&grant)?
            || !get(&grant, "op")?.eq("grant_keyword_until_end_of_turn")?
            || !get(&grant, "keyword")?.eq(if color { "Protection" } else { &id })?
        {
            return Ok(None);
        }
        if color {
            let Some(fragment) = decode_protection(&get(&grant, "ability_fragment")?)? else {
                return Ok(None);
            };
            if !fragment.getattr("quality")?.eq(&id)? {
                return Ok(None);
            }
        }
        let owned = exact_temporary_target_dependencies(&branch, target, mechanics)?;
        if !truth(&owned)? {
            return Ok(None);
        }
        dependencies.extend(strings(&owned)?);
    }
    Ok(Some(dependencies))
}

fn strings(value: &Value<'_>) -> PyResult<BTreeSet<String>> {
    value.try_iter()?.map(|row| row?.extract()).collect()
}

fn exact_temporary_target_dependencies<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &BTreeSet<String>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    let _depth = RecursiveCall::enter(py, c" while validating temporary target effects")?;
    if has_field(effects, PROTECTION_FIELD)? {
        return typed_protection_dependencies(effects, target, mechanics);
    }
    if mechanics.contains(LAND_MECHANIC) {
        return marked_result_dependencies(effects, target, mechanics, true);
    }
    if mechanics.contains(COLOR_MECHANIC) {
        return marked_result_dependencies(effects, target, mechanics, false);
    }
    if !mechanics.contains(TEMP)
        || !(1..=4).contains(&effects.len()?)
        || !truth(&call(
            py,
            TARGET_SHAPES,
            "direct_permanent_target_schema_is_closed",
            (target,),
            None,
        )?)?
    {
        return tuple(py, &[]);
    }
    attr(py, DIRECT, "DirectPermanentTargetSpec")?.call_method1("from_target_schema", (target,))?;
    let mut owned = strings(&append_target_dependencies(
        target,
        &[TEMP_CAP, REVALIDATE],
    )?)?;
    let keywords = closed_keywords(py)?;
    let mut seen = HashSet::new();
    for effect in effects.try_iter()? {
        let effect = effect?;
        let operation: String = get(&effect, "op")?.extract().unwrap_or_default();
        let condition = get(&effect, "target_condition")?;
        if !class_condition_ok(&condition)? {
            return tuple(py, &[]);
        }
        let conditional = !condition.is_none();
        let mut base = vec!["op", "card"];
        if conditional {
            base.push("target_condition");
        }
        match operation.as_str() {
            "modify_stats_until_end_of_turn" => {
                base.extend(["power", "toughness"]);
                if !exact_fields(&effect, &base)? || !get(&effect, "card")?.eq("$target.0")? {
                    return tuple(py, &[]);
                }
                for stat in ["power", "toughness"] {
                    let value = get(&effect, stat)?;
                    if !value.get_type().is(&py.get_type::<PyInt>())
                        && !(value.get_type().is(&py.get_type::<PyString>())
                            && (value.eq("$x")? || value.eq("$neg_x")?))
                    {
                        return tuple(py, &[]);
                    }
                }
                owned.insert(FIXED.into());
            }
            "grant_keyword_until_end_of_turn" => {
                let fragment = get(&effect, "ability_fragment")?;
                base.push("keyword");
                if !fragment.is_none() {
                    base.push("ability_fragment");
                }
                let keyword = get(&effect, "keyword")?;
                let Some(name) = keyword
                    .extract::<String>()
                    .ok()
                    .filter(|_| keyword.get_type().is(&py.get_type::<PyString>()))
                else {
                    return tuple(py, &[]);
                };
                let protection = name == "Protection";
                if !exact_fields(&effect, &base)?
                    || !get(&effect, "card")?.eq("$target.0")?
                    || !keywords.contains(&name)
                    || !seen.insert((name, condition.str()?.to_str()?.to_owned()))
                    || (protection == fragment.is_none())
                    || (!fragment.is_none() && decode_protection(&fragment)?.is_none())
                {
                    return tuple(py, &[]);
                }
                owned.insert(FIXED.into());
                if protection {
                    owned.insert(DEBT.into());
                }
            }
            "choose_option" => {
                let Some(scope) = normal_choice(&effect, target, mechanics, &keywords)? else {
                    return tuple(py, &[]);
                };
                owned.extend(scope);
            }
            "grant_declaration_restriction_until_end_of_turn" => {
                if !exact_fields(&effect, &["op", "card", "restriction"])?
                    || !get(&effect, "card")?.eq("$target.0")?
                    || !get(&effect, "restriction")?.eq("unblockable")?
                {
                    return tuple(py, &[]);
                }
                owned.extend([
                    "combat.declaration.typed_components".into(),
                    "continuous.resolution.declaration_rules_until_end_of_turn".into(),
                ]);
            }
            "regenerate" => {
                if !exact_fields(&effect, &["op", "card"])?
                    || !get(&effect, "card")?.eq("$target.0")?
                {
                    return tuple(py, &[]);
                }
                let kwargs = fields!(py, "effects" => (&effect,), "target_schema" => target, "mechanic_ids" => ("regenerate", "cr-115-targets"));
                let result = call(
                    py,
                    "quorune.rules.destruction_regeneration_capability_shapes",
                    "self_regeneration_node_capabilities",
                    (),
                    Some(&kwargs),
                )?;
                if !truth(&result)? {
                    return tuple(py, &[]);
                }
                owned.extend(strings(&result)?);
            }
            _ => return tuple(py, &[]),
        }
    }
    tuple(
        py,
        &owned.iter().map(|dep| string(py, dep)).collect::<Vec<_>>(),
    )
}

#[pyclass]
pub(crate) struct TemporaryInteractionShapes;

#[pymethods]
impl TemporaryInteractionShapes {
    #[staticmethod]
    fn temporary_target_interaction_node_capabilities<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        exact_temporary_target_dependencies(effects, target, &normalize_mechanics(mechanics)?)
    }
    #[staticmethod]
    fn chosen_card_type_protection_runtime_dependencies<'py>(
        program: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        protection_runtime(program)
    }
    #[staticmethod]
    fn marked_result_runtime_dependencies<'py>(
        program: &Value<'py>,
        land: bool,
    ) -> PyResult<Value<'py>> {
        let py = program.py();
        let effects = program.getattr("effects")?;
        let mechanics = normalize_mechanics(&program.getattr("coverage")?)?;
        let capabilities = program.getattr("capability_dependencies")?;
        let (marker, capability, field) = if land {
            (LAND_MECHANIC, LAND_CAP, LAND_FIELD)
        } else {
            (COLOR_MECHANIC, COLOR_CAP, COLOR_FIELD)
        };
        if !mechanics.contains(marker)
            && !capabilities.contains(capability)?
            && !has_field(&effects, field)?
        {
            return tuple(py, &[]);
        }
        let result = marked_result_dependencies(
            &effects,
            &program.getattr("target_schema")?,
            &mechanics,
            land,
        )?;
        if land {
            let cost = program.getattr("cost_schema")?;
            let cost = if cost.is_none() {
                cost
            } else {
                get(&cost, "loyalty_delta")?
            };
            if !truth(&result)?
                || !activation_scope(program)?
                || !cost.get_type().is(&py.get_type::<PyInt>())
                || !cost.lt(0)?
            {
                return Err(error(
                    "A land-count sign choice requires its original paid loyalty activation",
                ));
            }
        } else if !truth(&result)? || !activation_scope(program)? {
            return Err(error(
                "Chosen-color grants require their exact battlefield activation and original creature target",
            ));
        }
        Ok(result)
    }
}
