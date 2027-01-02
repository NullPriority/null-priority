//! Closed target-bound temporary interaction descriptors and choice results.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString};

use crate::python_protection_fragments::quality_from_text;
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, sequence, string, truth, tuple,
    values,
};

pub(super) const RULES: &str = "quorune.rules.temporary_target_interactions";
const FRAGMENTS: &str = "quorune.ability_fragments";
const OBJECT_QUERY: &str = "quorune.object_query";
const IMMUTABLE: &str = "quorune.replacement.immutable";
pub(super) const PROTECTION_FIELD: &str = "chosen_card_type_target_protection_version";
const SIGN_FIELD: &str = "chosen_land_count_modifier_version";
const DEBT: &[(&str, &str)] = &[
    ("W", "White"),
    ("U", "Blue"),
    ("B", "Black"),
    ("R", "Red"),
    ("G", "Green"),
    ("colorless", "Colorless"),
];

fn error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn condition_error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, RULES, "TemporaryTargetInteractionError")
        .and_then(|class| class.call1((message,)))
    {
        Ok(value) => PyErr::from_value(value),
        Err(error) => error,
    }
}

fn frozen_equal(first: &Value<'_>, second: &Value<'_>) -> PyResult<bool> {
    let cls = attr(first.py(), IMMUTABLE, "FrozenMap")?;
    cls.call1((first,))?.eq(cls.call1((second,))?)
}

fn option<'py>(
    py: Python<'py>,
    id: &Value<'py>,
    label: &Value<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    Ok(fields!(py, "id" => id, "label" => label))
}

fn protection_grant<'py>(card: &Value<'py>, fragment: &Value<'py>) -> PyResult<Value<'py>> {
    let py = card.py();
    Ok(fields!(py, "op" => "grant_keyword_until_end_of_turn", "card" => card, "keyword" => "Protection",
        "ability_fragment" => call(py, FRAGMENTS, "ability_fragment_to_dict", (fragment,), None)?).into_any())
}

pub(super) fn make_protection_choice<'py>(
    player: &Value<'py>,
    card: &Value<'py>,
    colorless: bool,
) -> PyResult<Value<'py>> {
    let py = player.py();
    let mut choices = Vec::new();
    let branches = PyDict::new(py);
    if colorless {
        for (id, display) in DEBT {
            let id = string(py, id);
            let fragment = quality_from_text(py, &display.to_ascii_lowercase())?
                .ok_or_else(|| error("The native protection choice is missing a typed quality"))?;
            choices.push(option(py, &id, &string(py, display))?);
            branches.set_item(id, PyList::new(py, [protection_grant(card, &fragment)?])?)?;
        }
    } else {
        let quality = attr(py, FRAGMENTS, "ProtectionQualityKind")?.getattr("CARD_TYPE")?;
        for card_type in attr(py, "quorune.type_subtype_vocabulary", "CARD_TYPES")?.try_iter()? {
            let id = card_type?;
            let label = id.call_method0("title")?;
            choices.push(option(py, &id, &label)?);
            let spec = call(py, FRAGMENTS, "ProtectionSpec", (&quality, &id), None)?;
            branches.set_item(id, PyList::new(py, [protection_grant(card, &spec)?])?)?;
        }
    }
    let value = fields!(py, "op" => "choose_option", "player" => player,
        "prompt" => if colorless { "Choose a color or colorless for protection." } else { "Choose a card type for protection." },
        "options" => PyList::new(py, choices)?, "then_by_choice" => branches);
    value.set_item(PROTECTION_FIELD, if colorless { 2 } else { 1 })?;
    Ok(value.into_any())
}

fn chosen_color_grants<'py>(player: &Value<'py>, card: &Value<'py>) -> PyResult<Value<'py>> {
    let py = player.py();
    let colors = attr(py, "quorune.qualified_hexproof", "HEXPROOF_COLORS")?;
    let toxic = call(
        py,
        FRAGMENTS,
        "ToxicSpec",
        (),
        Some(&fields!(py, "value" => 1)),
    )?;
    let toxic = call(py, FRAGMENTS, "ability_fragment_to_dict", (toxic,), None)?;
    let choices = PyList::empty(py);
    let branches = PyDict::new(py);
    for pair in colors.call_method0("items")?.try_iter()? {
        let pair = pair?;
        let color = pair.get_item(1)?;
        let name = pair.get_item(0)?.call_method0("title")?;
        choices.append(option(py, &color, &name)?)?;
        let grant = fields!(py, "op" => "apply_source_characteristics_until_end_of_turn", "schema_version" => 7,
            "card" => card, "keywords" => PyList::new(py, [format!("Hexproof From {}", name.str()?)])?,
            "ability_fragments" => PyList::new(py, [&toxic])?, "exclude_source" => false, "printed_only" => false);
        let restriction = call(
            py,
            "quorune.fixed_blocker_restrictions",
            "FixedBlockerRestrictionSpec",
            ("color", &color),
            Some(&fields!(py, "schema_version" => 3)),
        )?
        .call_method0("to_dict")?;
        let restriction = fields!(py, "op" => "grant_declaration_restriction_until_end_of_turn", "card" => card, "restriction" => restriction);
        branches.set_item(color, PyList::new(py, [grant, restriction])?)?;
    }
    Ok(fields!(py, "op" => "choose_option", "chosen_color_target_grants_version" => 1,
        "player" => player, "prompt" => "Choose a color.", "options" => choices, "then_by_choice" => branches).into_any())
}

fn original_activated_target<'py>(
    stack: &Value<'py>,
    actor: &Value<'py>,
    controller: &Value<'py>,
    query: &Value<'py>,
    failure: &str,
) -> PyResult<Value<'py>> {
    let py = stack.py();
    if stack.is_none()
        || !stack.getattr("controller")?.eq(actor)?
        || !actor.eq(controller)?
        || !query.getattr("active_seats")?.contains(actor)?
    {
        return Err(error(failure));
    }
    let kind: String = stack.getattr("kind")?.extract().unwrap_or_default();
    let targets = stack.getattr("targets")?;
    if !matches!(
        kind.as_str(),
        "activated_ability" | "activated_ability_copy"
    ) || targets.len()? != 1
    {
        return Err(error(failure));
    }
    let target = targets.get_item(0)?;
    if !target.get_type().is(&py.get_type::<PyString>()) {
        return Err(error(failure));
    }
    Ok(target)
}

fn current_target<'py>(
    stack: &Value<'py>,
    id: &Value<'py>,
    query: &Value<'py>,
    positive_snapshot: bool,
    failure: &str,
) -> PyResult<Value<'py>> {
    let py = query.py();
    let snapshot = stack
        .getattr("target_snapshots")?
        .call_method1("get", (id,))?;
    if !map(&snapshot)? {
        return Err(error(failure));
    }
    let object_id = get(&snapshot, "object_id")?;
    let incarnation = get(&snapshot, "zone_change_counter")?;
    if !object_id.get_type().is(&py.get_type::<PyString>())
        || !incarnation.get_type().is(&py.get_type::<PyInt>())
        || positive_snapshot && ((object_id.len()? == 0) || incarnation.lt(0)?)
    {
        return Err(error(failure));
    }
    let row = query.call_method(
        "object",
        (id,),
        Some(&fields!(py, "zones" => ("battlefield",))),
    )?;
    let identity = format!("{}@{}", object_id.str()?, incarnation.str()?);
    if row.is_none()
        || truth(&row.getattr("phased_out")?)?
        || !row.getattr("logical_object_id")?.eq(identity)?
        || !row.getattr("types")?.contains("creature")?
    {
        return Ok(py.None().into_bound(py));
    }
    Ok(row)
}

fn protection_target_result<'py>(
    effect: &Value<'py>,
    stack: &Value<'py>,
    actor: &Value<'py>,
    controller: &Value<'py>,
    choices: &Value<'py>,
    chosen: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let v2 = exact_int(&get(effect, PROTECTION_FIELD)?, 2)?;
    let noun = if v2 {
        "color or colorless"
    } else {
        "card type"
    };
    let target = original_activated_target(
        stack,
        actor,
        controller,
        query,
        &format!("The {noun} choice lost its original resolving activation or target"),
    )?;
    let expected = make_protection_choice(actor, &target, v2)?;
    let branches = get(&expected, "then_by_choice")?;
    let needed = PySet::new(py, values(&branches)?)?;
    if !exact_int(&get(effect, PROTECTION_FIELD)?, if v2 { 2 } else { 1 })?
        || !choices.eq(needed)?
        || !branches.contains(chosen)?
        || !frozen_equal(effect, &expected)?
    {
        return Err(error(&format!(
            "Choose one canonical {noun} for the original creature"
        )));
    }
    let row = current_target(
        stack,
        &target,
        query,
        true,
        &format!("The {noun} choice requires its original target incarnation"),
    )?;
    if row.is_none()
        || !row.getattr("controller")?.eq(actor)?
        || v2 && row.getattr("keywords")?.contains("shroud")?
    {
        return tuple(py, &[]);
    }
    tuple(py, &values(&branches.get_item(chosen)?)?)
}

fn land_sign<'py>(
    subtype: &Value<'py>,
    actor: &Value<'py>,
    card: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = subtype.py();
    if !subtype.get_type().is(&py.get_type::<PyString>())
        || !attr(py, "quorune.basic_land_types", "BASIC_LAND_MANA")?.contains(subtype)?
    {
        return Err(error("The modifier needs a canonical basic land subtype"));
    }
    let options = [
        option(py, &string(py, "increase"), &string(py, "+X/+X"))?,
        option(py, &string(py, "decrease"), &string(py, "-X/-X"))?,
    ];
    Ok(fields!(py, "op" => "choose_option", "chosen_land_count_modifier_version" => 1,
        "player" => actor, "card" => card, "land_subtype" => subtype,
        "prompt" => "Choose whether to increase or decrease the creature's power and toughness.", "options" => PyList::new(py, options)?).into_any())
}

fn land_result<'py>(
    effect: &Value<'py>,
    stack: &Value<'py>,
    actor: &Value<'py>,
    controller: &Value<'py>,
    choices: &Value<'py>,
    selected: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let target = original_activated_target(
        stack,
        actor,
        controller,
        query,
        "The sign choice lost its original resolving activation or target",
    )?;
    let subtype = get(effect, "land_subtype")?;
    let increase = selected.eq("increase")?;
    if !get(effect, SIGN_FIELD)?
        .get_type()
        .is(&py.get_type::<PyInt>())
        || !choices.eq(PySet::new(py, ["increase", "decrease"])?)?
        || (!increase && !selected.eq("decrease")?)
        || !frozen_equal(effect, &land_sign(&subtype, actor, &target)?)?
    {
        return Err(error(
            "The sign choice changed its bound target or quantity",
        ));
    }
    let row = current_target(
        stack,
        &target,
        query,
        false,
        "The sign choice requires the announced target incarnation",
    )?;
    if row.is_none() {
        return tuple(py, &[]);
    }
    let domain = fields!(py, "zones" => ("battlefield",), "controller" => actor);
    let objects = query.call_method("objects", (), Some(&domain))?;
    domain.set_item("types_all", ("land",))?;
    domain.set_item("subtypes_all", (subtype,))?;
    let predicate = call(py, OBJECT_QUERY, "ObjectQuerySpec", (), Some(&domain))?;
    let count = call(
        py,
        OBJECT_QUERY,
        "query_objects",
        (objects, predicate),
        None,
    )?
    .len()? as i64;
    if count == 0 {
        return tuple(py, &[]);
    }
    let delta = if increase { count } else { -count };
    tuple(py, &[fields!(py, "op" => "modify_stats_until_end_of_turn", "card" => target, "power" => delta, "toughness" => delta).into_any()])
}

fn conditions_error(error: PyErr, py: Python<'_>) -> PyErr {
    if !error.is_instance_of::<PyValueError>(py) && !error.is_instance_of::<PyTypeError>(py) {
        return error;
    }
    let display = error.to_string();
    let message = error.value(py).str();
    let wrapped = condition_error(
        py,
        message
            .as_ref()
            .ok()
            .and_then(|value| value.to_str().ok())
            .unwrap_or(&display),
    );
    wrapped.set_cause(py, Some(error));
    wrapped
}

#[pyclass]
pub(crate) struct TemporaryInteractions;

#[pymethods]
impl TemporaryInteractions {
    #[staticmethod]
    fn chosen_color_target_grant_effect<'py>(
        player: &Value<'py>,
        card: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        chosen_color_grants(player, card)
    }
    #[staticmethod]
    fn chosen_protection_effect<'py>(
        player: &Value<'py>,
        card: &Value<'py>,
        colorless: bool,
    ) -> PyResult<Value<'py>> {
        make_protection_choice(player, card, colorless)
    }
    #[staticmethod]
    fn chosen_protection_target_result<'py>(
        effect: &Value<'py>,
        stack: &Value<'py>,
        actor: &Value<'py>,
        controller: &Value<'py>,
        choices: &Value<'py>,
        selected: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        protection_target_result(effect, stack, actor, controller, choices, selected, query)
    }
    #[staticmethod]
    fn land_count_sign_effect<'py>(
        subtype: &Value<'py>,
        player: &Value<'py>,
        card: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        land_sign(subtype, player, card)
    }
    #[staticmethod]
    fn land_count_sign_payload_dependencies<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        let py = value.py();
        if !value.contains(SIGN_FIELD)? {
            return tuple(py, &[]);
        }
        if !exact_int(&get(value, SIGN_FIELD)?, 1)?
            || !frozen_equal(
                value,
                &land_sign(
                    &get(value, "land_subtype")?,
                    &string(py, "$controller"),
                    &string(py, "$target.0"),
                )?,
            )?
        {
            return Err(error(
                "The land-count sign choice requires its exact target, actor and choices",
            ));
        }
        tuple(
            py,
            &[
                attr(py, RULES, "LAND_COUNT_SIGN_CAPABILITY")?,
                attr(py, RULES, "TEMPORARY_TARGET_INTERACTION_CAPABILITY")?,
                string(py, "target.revalidate_resolution"),
                string(
                    py,
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                ),
            ],
        )
    }
    #[staticmethod]
    fn land_count_signed_target_result<'py>(
        effect: &Value<'py>,
        stack: &Value<'py>,
        actor: &Value<'py>,
        controller: &Value<'py>,
        choices: &Value<'py>,
        selected: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        land_result(effect, stack, actor, controller, choices, selected, query)
    }
    #[staticmethod]
    fn validate_condition(value: &Value<'_>) -> PyResult<()> {
        let py = value.py();
        let has_any_counter = value.getattr("has_any_counter")?;
        let queries = values(&value.getattr("queries_any")?)?;
        let cls = attr(py, OBJECT_QUERY, "ObjectQuerySpec")?;
        if !has_any_counter.get_type().is(&py.get_type::<PyBool>())
            || queries.len() > 2
            || (queries.is_empty() && !truth(&has_any_counter)?)
        {
            return Err(condition_error(
                py,
                "Target condition is outside the closed grammar",
            ));
        }
        for query in &queries {
            if !query.is_instance(&cls)? {
                return Err(condition_error(
                    py,
                    "Target condition is outside the closed grammar",
                ));
            }
            if !query.getattr("zones")?.eq(("battlefield",))?
                || !query.getattr("owner")?.is_none()
                || !query.getattr("controller")?.is_none()
                || truth(&query.getattr("excluded_controllers")?)?
                || truth(&query.getattr("include_phased_out")?)?
                || !query.getattr("known_to_actor")?.is_none()
                || !query.getattr("exclude_ref")?.is_none()
            {
                return Err(condition_error(
                    py,
                    "Target condition query is outside the current public boundary",
                ));
            }
        }
        attr(py, "builtins", "object")?
            .call_method1("__setattr__", (value, "queries_any", tuple(py, &queries)?))?;
        Ok(())
    }
    #[staticmethod]
    fn condition_to_dict<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        let py = value.py();
        let queries = value
            .getattr("queries_any")?
            .try_iter()?
            .map(|query| query?.call_method0("to_dict"))
            .collect::<PyResult<Vec<_>>>()?;
        Ok(fields!(py, "queries_any" => PyList::new(py, queries)?, "has_any_counter" => value.getattr("has_any_counter")?).into_any())
    }
    #[staticmethod]
    fn condition_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
        let py = value.py();
        if !map(value)? || !exact_fields(value, &["queries_any", "has_any_counter"])? {
            return Err(condition_error(
                py,
                "Target condition fields are incomplete or unknown",
            ));
        }
        let raw_queries = get(value, "queries_any")?;
        if !sequence(&raw_queries) {
            return Err(condition_error(
                py,
                "Target condition queries must be an array",
            ));
        }
        let cls = attr(py, OBJECT_QUERY, "ObjectQuerySpec")?;
        let queries = raw_queries
            .try_iter()?
            .map(|query| {
                cls.call_method1("from_dict", (query?,))
                    .map_err(|err| conditions_error(err, py))
            })
            .collect::<PyResult<Vec<_>>>()?;
        class.call((), Some(&fields!(py, "queries_any" => tuple(py, &queries)?, "has_any_counter" => get(value, "has_any_counter")?)))
    }
    #[staticmethod]
    fn condition_matches(value: &Value<'_>, row: &Value<'_>) -> PyResult<bool> {
        let py = value.py();
        if !row.is_instance(&attr(py, OBJECT_QUERY, "ObjectQueryResult")?)? {
            return Err(condition_error(
                py,
                "Target condition requires current typed characteristics",
            ));
        }
        if truth(&value.getattr("has_any_counter")?)? {
            for n in row
                .getattr("counters")?
                .call_method0("values")?
                .try_iter()?
            {
                if call(py, "builtins", "int", (n?,), None)?.gt(0)? {
                    return Ok(true);
                }
            }
        }
        for query in value.getattr("queries_any")?.try_iter()? {
            if truth(&call(
                py,
                OBJECT_QUERY,
                "object_matches_query",
                (row, query?),
                None,
            )?)? {
                return Ok(true);
            }
        }
        Ok(false)
    }
    #[staticmethod]
    fn guarantees_creature(value: &Value<'_>) -> PyResult<bool> {
        let queries = value.getattr("queries_any")?;
        if truth(&value.getattr("has_any_counter")?)? || queries.len()? == 0 {
            return Ok(false);
        }
        for query in queries.try_iter()? {
            let query = query?;
            if !query.getattr("types_all")?.contains("creature")?
                && !query.getattr("types_any")?.eq(("creature",))?
            {
                return Ok(false);
            }
        }
        Ok(true)
    }
}
