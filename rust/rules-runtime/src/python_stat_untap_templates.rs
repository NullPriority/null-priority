use crate::stat_untap_templates as grammar;
use crate::stat_untap_templates::{
    CONTROLLER_MECHANICS, OPERATION, Scope, TARGET_MECHANICS, VERSION_FIELD,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyMapping, PyString, PyTuple};
use std::collections::BTreeSet;

const FIXED_PUBLIC_SET: &str = "modify-public-creature-set-fixed-characteristics-eot-v1";
const FIXED_STATS: &str = "continuous.resolution.fixed_characteristics_until_end_of_turn";
const FIXED_TAP_SET: &str = "permanent.tap_state.fixed_set";

fn schema<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
    let target = PyDict::new(py);
    target.set_item("zones", ["player"])?;
    target.set_item("categories", ["player"])?;
    target.set_item("player_relation", "any")?;
    target.set_item("count", 1)?;
    Ok(target)
}

#[pyfunction]
pub fn player_stat_untap_target_schema(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    schema(py)
}

fn controller_cast_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let controller = PyDict::new(py);
    controller.set_item("field", "controller")?;
    controller.set_item("op", "eq")?;
    controller.set_item("value", "$source.controller")?;
    let creature = PyDict::new(py);
    creature.set_item("field", "types")?;
    creature.set_item("op", "contains_any")?;
    creature.set_item("value", ["creature"])?;
    let absence = PyDict::new(py);
    absence.set_item("not", creature)?;
    let condition = PyDict::new(py);
    condition.set_item("all", PyList::new(py, [controller, absence])?)?;
    Ok(condition)
}

fn values<'py>(data: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyDict>> {
    let table = PyDict::new(data.py());
    table.update(data.cast::<PyMapping>()?)?;
    Ok(table)
}

fn nonzero_stats(power: &Bound<'_, PyAny>, toughness: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(power.is_exact_instance_of::<PyInt>()
        && toughness.is_exact_instance_of::<PyInt>()
        && (!power.eq(0)? || !toughness.eq(0)?))
}

#[pyfunction]
pub fn validate_player_stat_untap_deltas(
    power: &Bound<'_, PyAny>,
    toughness: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if !nonzero_stats(power, toughness)? {
        return Err(PyValueError::new_err(
            "Player creature stats require fixed nonzero additive deltas",
        ));
    }
    Ok(())
}

#[pyfunction]
pub fn validate_stat_untap_subtypes(
    subtypes: &Bound<'_, PyAny>,
    canonical: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if subtypes.is_none() {
        return Ok(());
    }
    let malformed = || {
        PyValueError::new_err("Controller stats and untap require a fixed canonical subtype set")
    };
    let subtypes = subtypes.cast_exact::<PyTuple>().map_err(|_| malformed())?;
    if !(1..=4).contains(&subtypes.len()) {
        return Err(malformed());
    }
    let mut prior: Option<String> = None;
    for subject in subtypes.iter() {
        if !subject.is_exact_instance_of::<PyString>()
            || !canonical.call1((&subject,))?.eq(&subject)?
        {
            return Err(malformed());
        }
        let subject: String = subject.extract()?;
        if prior.as_ref().is_some_and(|previous| previous >= &subject) {
            return Err(malformed());
        }
        prior = Some(subject);
    }
    Ok(())
}

#[pyfunction]
pub fn encode_player_stat_untap<'py>(
    power: &Bound<'py, PyAny>,
    toughness: &Bound<'py, PyAny>,
    controller: bool,
    subtypes: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let scope = if !controller {
        Scope::TargetPlayer
    } else if subtypes.is_none() {
        Scope::ControllerCreatures
    } else {
        Scope::ControllerSubtypes
    };
    let effect = PyDict::new(power.py());
    effect.set_item("op", OPERATION)?;
    effect.set_item(VERSION_FIELD, scope.version())?;
    effect.set_item("player", scope.role())?;
    effect.set_item("power", power)?;
    effect.set_item("toughness", toughness)?;
    if scope == Scope::ControllerSubtypes {
        effect.set_item(
            "subtypes",
            PyList::new(
                power.py(),
                subtypes.try_iter()?.collect::<PyResult<Vec<_>>>()?,
            )?,
        )?;
    }
    Ok(effect)
}

#[pyfunction]
pub fn player_stat_untap_receivers<'py>(
    player: &Bound<'py, PyAny>,
    subtypes: &Bound<'py, PyAny>,
    object_query: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = player.py();
    let props = PyDict::new(py);
    props.set_item("zones", PyTuple::new(py, ["battlefield"])?)?;
    props.set_item("controller", player)?;
    if subtypes.is_none() {
        props.set_item("types_all", PyTuple::new(py, ["creature"])?)?;
    } else {
        props.set_item("subtypes_any", subtypes)?;
    }
    object_query.call((), Some(&props))
}

fn decoded<'py>(
    effect: &Bound<'py, PyAny>,
    resolved: bool,
    target_spec: &Bound<'py, PyAny>,
    controller_spec: &Bound<'py, PyAny>,
) -> PyResult<(Scope, Bound<'py, PyAny>, Bound<'py, PyAny>)> {
    let effect = values(effect)?;
    let version = effect.get_item(VERSION_FIELD)?;
    let Some(scope) = version
        .filter(|value| value.is_exact_instance_of::<PyInt>())
        .and_then(|value| value.extract::<i64>().ok())
        .and_then(Scope::read)
    else {
        return Err(PyValueError::new_err(
            "Stats and untap require a supported versioned instruction",
        ));
    };
    let mut required = BTreeSet::from(["op", VERSION_FIELD, "player", "power", "toughness"]);
    if scope == Scope::ControllerSubtypes {
        required.insert("subtypes");
    }
    let mut allowed = required.clone();
    if resolved {
        allowed.extend(["reason", "_runtime_source"]);
    }
    let fields: BTreeSet<String> = effect.keys().extract::<Vec<_>>()?.into_iter().collect();
    let fields: BTreeSet<&str> = fields.iter().map(String::as_str).collect();
    if !required.is_subset(&fields)
        || !fields.is_subset(&allowed)
        || !effect.as_any().get_item("op")?.eq(OPERATION)?
    {
        return Err(PyValueError::new_err(
            "Stats and untap require the exact versioned instruction",
        ));
    }
    let player = effect.as_any().get_item("player")?;
    if !player.is_exact_instance_of::<PyString>() {
        return Err(PyValueError::new_err(
            "Stats and untap require the original bound player role",
        ));
    }
    let identity: String = player.extract()?;
    if (resolved && (identity.is_empty() || identity.starts_with('$')))
        || (!resolved && identity != scope.role())
    {
        return Err(PyValueError::new_err(
            "Stats and untap require the original bound player role",
        ));
    }
    let power = effect.as_any().get_item("power")?;
    let toughness = effect.as_any().get_item("toughness")?;
    let spec = match scope {
        Scope::TargetPlayer => target_spec.call1((power, toughness))?,
        Scope::ControllerCreatures => {
            controller_spec.call1((power, toughness, effect.py().None()))?
        }
        Scope::ControllerSubtypes => {
            let raw = effect.as_any().get_item("subtypes")?;
            if !raw.is_instance_of::<PyList>() && !raw.is_instance_of::<PyTuple>() {
                return Err(PyValueError::new_err(
                    "Controller stats and untap require an ordered subtype array",
                ));
            }
            let subtypes =
                PyTuple::new(effect.py(), raw.try_iter()?.collect::<PyResult<Vec<_>>>()?)?;
            controller_spec.call1((power, toughness, subtypes))?
        }
    };
    Ok((scope, spec, player))
}

#[pyfunction]
pub fn decode_player_stat_untap<'py>(
    effect: &Bound<'py, PyAny>,
    resolved: bool,
    target_spec: &Bound<'py, PyAny>,
    controller_spec: &Bound<'py, PyAny>,
) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)> {
    let (_, spec, player) = decoded(effect, resolved, target_spec, controller_spec)?;
    Ok((spec, player))
}

fn stat_dependencies<'py>(
    effects: &Bound<'py, PyAny>,
    target_schema: &Bound<'py, PyAny>,
    mechanics: &BTreeSet<String>,
    target_spec: &Bound<'py, PyAny>,
    controller_spec: &Bound<'py, PyAny>,
    thaw: &Bound<'py, PyAny>,
) -> PyResult<Option<(Scope, Vec<&'static str>)>> {
    if effects.len()? != 1 {
        return Ok(None);
    }
    let scope = match decoded(&effects.get_item(0)?, false, target_spec, controller_spec) {
        Ok((scope, _, _)) => scope,
        Err(error)
            if error.is_instance_of::<pyo3::exceptions::PyTypeError>(effects.py())
                || error.is_instance_of::<PyValueError>(effects.py()) =>
        {
            return Ok(None);
        }
        Err(error) => return Err(error),
    };
    let target = scope == Scope::TargetPlayer;
    let spell = scope == Scope::ControllerCreatures && !mechanics.contains(CONTROLLER_MECHANICS[2]);
    let mechanics_required = if spell {
        &CONTROLLER_MECHANICS[..2]
    } else if target {
        &TARGET_MECHANICS[..]
    } else {
        &CONTROLLER_MECHANICS[..]
    };
    if !mechanics_required
        .iter()
        .all(|label| mechanics.contains(*label))
    {
        return Ok(None);
    }
    if target {
        if target_schema.is_none() || target_schema.cast::<PyMapping>().is_err() {
            return Ok(None);
        }
        let schema_has_count = values(target_schema)?
            .get_item("count")?
            .is_some_and(|count| count.is_exact_instance_of::<PyInt>());
        if !schema_has_count || !thaw.call1((target_schema,))?.eq(schema(effects.py())?)? {
            return Ok(None);
        }
    } else if !target_schema.is_none() {
        return Ok(None);
    }
    let mut required = vec![scope.capability(), FIXED_STATS, FIXED_TAP_SET];
    if target {
        required.push("target.revalidate_resolution");
    } else if !spell {
        required.push("trigger.event.normalized_spell_cast");
    }
    Ok(Some((scope, required)))
}

#[pyfunction]
pub fn player_stat_untap_node_dependencies<'py>(
    effects: &Bound<'py, PyAny>,
    target_schema: &Bound<'py, PyAny>,
    mechanics: BTreeSet<String>,
    target_spec: &Bound<'py, PyAny>,
    controller_spec: &Bound<'py, PyAny>,
    thaw: &Bound<'py, PyAny>,
) -> PyResult<Vec<&'static str>> {
    Ok(stat_dependencies(
        effects,
        target_schema,
        &mechanics,
        target_spec,
        controller_spec,
        thaw,
    )?
    .map_or_else(Vec::new, |(_, required)| required))
}

#[pyfunction]
pub fn player_stat_untap_program_dependencies<'py>(
    program: &Bound<'py, PyAny>,
    target_spec: &Bound<'py, PyAny>,
    controller_spec: &Bound<'py, PyAny>,
    thaw: &Bound<'py, PyAny>,
    freeze: &Bound<'py, PyAny>,
) -> PyResult<Vec<&'static str>> {
    let spell = program.getattr("event")?.eq("resolve")?;
    let mechanics = TARGET_MECHANICS
        .into_iter()
        .chain(
            CONTROLLER_MECHANICS
                .into_iter()
                .take(if spell { 2 } else { 3 }),
        )
        .map(str::to_owned)
        .collect();
    let supplied = stat_dependencies(
        &program.getattr("effects")?,
        &program.getattr("target_schema")?,
        &mechanics,
        target_spec,
        controller_spec,
        thaw,
    )?;
    let Some((scope, required)) = supplied else {
        return Err(PyValueError::new_err(
            "Stats and untap require the complete original trigger",
        ));
    };
    if !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || !program.getattr("trigger_limit")?.is_none()
    {
        return Err(PyValueError::new_err(
            "Stats and untap require the complete original trigger",
        ));
    }
    let event = program.getattr("event")?;
    let zone = program.getattr("active_zone")?;
    let condition = program.getattr("event_condition")?;
    if spell {
        if scope != Scope::ControllerCreatures
            || !zone.eq("stack")?
            || !condition.is_none()
            || !program
                .getattr("ability_id")?
                .extract::<String>()?
                .starts_with("spell:")
        {
            return Err(PyValueError::new_err(
                "Stats and untap require the original controller spell",
            ));
        }
    } else if scope == Scope::TargetPlayer {
        if !event.eq("permanent.enter.self")? || !zone.eq("battlefield")? || !condition.is_none() {
            return Err(PyValueError::new_err(
                "Player creature stats and untap require the complete original self-entry trigger",
            ));
        }
    } else {
        let expected = freeze.call1((controller_cast_condition(program.py())?,))?;
        if !event.eq("spell.cast")?
            || !zone.eq("battlefield")?
            || condition.is_none()
            || !freeze.call1((condition,))?.eq(expected)?
        {
            return Err(PyValueError::new_err(
                "Controller stats and untap require the original noncreature cast",
            ));
        }
    }
    Ok(required)
}

fn build_query<'py>(
    constructor: &Bound<'py, PyAny>,
    controller: &str,
    selection_field: &str,
    selection: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = constructor.py();
    let props = PyDict::new(py);
    props.set_item("zones", PyTuple::new(py, ["battlefield"])?)?;
    props.set_item("controller", controller)?;
    props.set_item(selection_field, selection)?;
    constructor.call((), Some(&props))
}

fn replace_query<'py>(
    replace: &Bound<'py, PyAny>,
    query: Bound<'py, PyAny>,
    name: &str,
    value: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let props = PyDict::new(query.py());
    props.set_item(name, value)?;
    replace.call((query,), Some(&props))
}

fn excluded_creature_subtype_query<'py>(
    constructor: &Bound<'py, PyAny>,
    subtypes: Vec<&str>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = constructor.py();
    let canonical = py
        .import("quorune.creature_subtypes")?
        .getattr("canonical_creature_subtype")?;
    let mut exclusions = BTreeSet::new();
    for subtype in subtypes {
        let canonical_subtype: Option<String> = canonical.call1((subtype,))?.extract()?;
        let Some(canonical_subtype) = canonical_subtype else {
            return Ok(None);
        };
        if !exclusions.insert(canonical_subtype) {
            return Ok(None);
        }
    }
    let props = PyDict::new(py);
    props.set_item("zones", PyTuple::new(py, ["battlefield"])?)?;
    props.set_item("types_all", PyTuple::new(py, ["creature"])?)?;
    props.set_item("excluded_subtypes", PyTuple::new(py, exclusions)?)?;
    constructor.call((), Some(&props)).map(Some)
}

#[pyfunction]
pub fn characteristic_public_receiver<'py>(
    subject: &str,
    normalized: &str,
    constructor: &Bound<'py, PyAny>,
    parse_subject: &Bound<'py, PyAny>,
    numeric_spec: &Bound<'py, PyAny>,
    replace: &Bound<'py, PyAny>,
    supported: &Bound<'py, PyAny>,
    controlled_flying: &Bound<'py, PyAny>,
) -> PyResult<Option<(Bound<'py, PyAny>, Bound<'py, PyAny>)>> {
    let py = constructor.py();
    if normalized == "creatures target player controls" {
        let types = PyTuple::new(py, ["creature"])?;
        let query = build_query(constructor, "$target.0", "types_all", types.as_any())?;
        return Ok(Some((query, schema(py)?.into_any())));
    }
    if let Some(subtypes) = grammar::excluded_creature_subtypes(normalized) {
        let Some(query) = excluded_creature_subtype_query(constructor, subtypes)? else {
            return Ok(None);
        };
        if !supported.call1((&query,))?.is_truthy()? {
            return Ok(None);
        }
        return Ok(Some((query, py.None().into_bound(py))));
    }
    let substituted = grammar::unowned_creature_subject(normalized);
    let material = substituted.as_deref().unwrap_or(subject);
    let numeric = grammar::numeric_subject(material);
    let parsed = parse_subject.call1((numeric.as_ref().map_or(material, |parts| parts.0),))?;
    if parsed.is_none() {
        return Ok(None);
    }
    let relation: String = parsed.get_item(0)?.extract()?;
    let mut query = parsed.get_item(1)?;
    if let Some((_, stat, greater, amount)) = numeric {
        if !query.getattr("types_all")?.contains("creature")? {
            return Ok(None);
        }
        let scoped = numeric_spec.call1((stat, greater, amount))?;
        query = replace_query(replace, query, "numeric_characteristic", &scoped)?;
    }
    let types = query.getattr("types_all")?;
    if !types.contains("creature")?
        && (types.is_truthy()?
            || !query.getattr("subtypes_all")?.is_truthy()?
                && !query.getattr("subtypes_any")?.is_truthy()?)
    {
        return Ok(None);
    }
    match relation.as_str() {
        "source_controller" => {
            let who = PyString::new(py, "$controller");
            query = replace_query(replace, query, "controller", who.as_any())?;
        }
        "source_opponents" => {
            let exclusions = PyTuple::new(py, ["$controller"])?;
            query = replace_query(replace, query, "excluded_controllers", exclusions.as_any())?;
        }
        "any" => {}
        _ => return Ok(None),
    }
    if parsed.get_item(2)?.is_truthy()? {
        let source = PyString::new(py, "$source");
        query = replace_query(replace, query, "exclude_ref", source.as_any())?;
    }
    if !query.eq(controlled_flying)? && !supported.call1((&query,))?.is_truthy()? {
        return Ok(None);
    }
    Ok(Some((query, py.None().into_bound(py))))
}

fn read_deltas<'py>(
    spec: grammar::Deltas<'_>,
    int_value: &Bound<'py, PyAny>,
) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)> {
    Ok((
        int_value.call1((spec.power,))?,
        int_value.call1((spec.toughness,))?,
    ))
}

fn compiled_untap_result<'py>(
    py: Python<'py>,
    template: &str,
    spec: Bound<'py, PyAny>,
    target: Bound<'py, PyAny>,
    mechanics: &[&str],
) -> PyResult<Bound<'py, PyTuple>> {
    let effect = spec.call_method0("to_effect")?;
    Ok((
        template,
        PyTuple::new(py, [effect])?,
        target,
        PyTuple::new(py, mechanics.iter().copied())?,
    )
        .into_pyobject(py)?)
}

#[pyfunction]
#[pyo3(signature = (normalized, public_query, constructor, controller_spec, int_value, spell=false))]
pub fn compile_controller_stat_untap<'py>(
    normalized: &str,
    public_query: &Bound<'py, PyAny>,
    constructor: &Bound<'py, PyAny>,
    controller_spec: &Bound<'py, PyAny>,
    int_value: &Bound<'py, PyAny>,
    spell: bool,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let Some(plan) = grammar::stat_untap(normalized) else {
        return Ok(None);
    };
    let py = constructor.py();
    if spell && plan.scope != Scope::ControllerCreatures {
        return Ok(None);
    }
    let (subtypes, label) = match plan.scope {
        Scope::ControllerCreatures => (
            py.None().into_bound(py),
            "controller-creature-stats-then-untap-v1",
        ),
        Scope::ControllerSubtypes => {
            let result = public_query.call1((format!("{} you control", plan.subject),))?;
            if result.is_none() || !result.get_item(1)?.is_none() {
                return Ok(None);
            }
            let query = result.get_item(0)?;
            let present = query.getattr("subtypes_any")?;
            let expected = build_query(constructor, "$controller", "subtypes_any", &present)?;
            if !query.eq(expected)? {
                return Ok(None);
            }
            let mut ordered: Vec<String> = present.extract()?;
            ordered.sort();
            (
                PyTuple::new(py, ordered)?.into_any(),
                "controller-subtype-stats-then-untap-v1",
            )
        }
        Scope::TargetPlayer => return Ok(None),
    };
    let (power, toughness) = read_deltas(plan.deltas, int_value)?;
    let spec = match controller_spec.call1((power, toughness, subtypes)) {
        Ok(spec) => spec,
        Err(error) if error.is_instance_of::<PyValueError>(py) => return Ok(None),
        Err(error) => return Err(error),
    };
    compiled_untap_result(
        py,
        label,
        spec,
        py.None().into_bound(py),
        if spell {
            &CONTROLLER_MECHANICS[..2]
        } else {
            &CONTROLLER_MECHANICS
        },
    )
    .map(Some)
}

#[pyfunction]
pub fn compile_fixed_public_stat_set<'py>(
    text: &str,
    normalized: &str,
    target_spec: &Bound<'py, PyAny>,
    same_name_spec: &Bound<'py, PyAny>,
    same_name_schema: &Bound<'py, PyAny>,
    same_name_mechanics: &Bound<'py, PyAny>,
    int_value: &Bound<'py, PyAny>,
    compile_controlled: &Bound<'py, PyAny>,
    public_query: &Bound<'py, PyAny>,
    controlled_flying: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = target_spec.py();
    if let Some(plan) =
        grammar::stat_untap(normalized).filter(|plan| plan.scope == Scope::TargetPlayer)
    {
        let (power, toughness) = read_deltas(plan.deltas, int_value)?;
        if !nonzero_stats(&power, &toughness)? {
            return Ok(None);
        }
        return compiled_untap_result(
            py,
            FIXED_PUBLIC_SET,
            target_spec.call1((power, toughness))?,
            schema(py)?.into_any(),
            &TARGET_MECHANICS,
        )
        .map(|result| Some(result.into_any()));
    }
    if let Some(deltas) = grammar::same_name_deltas(text) {
        let (power, toughness) = read_deltas(deltas, int_value)?;
        if nonzero_stats(&power, &toughness)? {
            let value = same_name_spec
                .call1((power, toughness))?
                .call_method0("to_effect")?;
            return Ok(Some(
                (
                    "modify-same-name-creature-stats-eot-v1",
                    PyTuple::new(py, [value])?,
                    same_name_schema.call0()?,
                    same_name_mechanics,
                )
                    .into_pyobject(py)?
                    .into_any(),
            ));
        }
    }
    let reorder = grammar::keyword_first(text);
    let text = reorder.as_deref().unwrap_or(text);
    let controlled = compile_controlled.call1((text,))?;
    if !controlled.is_none() {
        return Ok(Some(
            (
                controlled.get_item(0)?,
                controlled.get_item(1)?,
                py.None(),
                controlled.get_item(2)?,
            )
                .into_pyobject(py)?
                .into_any(),
        ));
    }
    let Some((subject, stats, phrase)) = grammar::until_body(text).and_then(grammar::result_parts)
    else {
        return Ok(None);
    };
    let verb = if stats { "get" } else { "gain" };
    let combined = grammar::printed_combined_stats(phrase);
    let phrase = combined.as_deref().unwrap_or(phrase);
    let represented = compile_controlled.call1((format!(
        "Creatures you control {verb} {phrase} until end of turn."
    ),))?;
    if represented.is_none() {
        return Ok(None);
    }
    let scope = public_query.call1((subject,))?;
    if scope.is_none() {
        return Ok(None);
    }
    let query = scope.get_item(0)?;
    let target = scope.get_item(1)?;
    let effect = values(&represented.get_item(1)?.get_item(0)?)?;
    effect.set_item("predicate", query.call_method0("to_dict")?)?;
    if query.eq(controlled_flying)? {
        let fields: BTreeSet<String> = effect.keys().extract::<Vec<_>>()?.into_iter().collect();
        if fields.iter().map(String::as_str).collect::<BTreeSet<_>>()
            != BTreeSet::from(["op", "predicate", "power", "toughness"])
            || !(effect.as_any().get_item("power")?.is_truthy()?
                || effect.as_any().get_item("toughness")?.is_truthy()?)
        {
            return Ok(None);
        }
    }
    let mut mechanics: BTreeSet<String> = represented
        .get_item(2)?
        .extract::<Vec<_>>()?
        .into_iter()
        .collect();
    if !target.is_none() {
        mechanics.insert("cr-115-targets".into());
    }
    Ok(Some(
        (
            FIXED_PUBLIC_SET,
            PyTuple::new(py, [effect])?,
            target,
            PyTuple::new(py, mechanics)?,
        )
            .into_pyobject(py)?
            .into_any(),
    ))
}

#[pyfunction]
fn native_captured_counter_untap_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "Put a +1/+1 counter on each creature you control. Untap those creatures.",
    )
}

#[pyfunction]
fn native_tapped_merfolk_group_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever one or more nontoken Merfolk you control become tapped, ",
        "create a 1/1 blue Merfolk creature token with hexproof."
    ))
}

#[pyfunction]
fn native_nontoken_merfolk_tap_controllers(rows: Vec<(String, bool, Vec<String>)>) -> Vec<String> {
    rows.into_iter()
        .filter_map(|(controller, is_token, subtypes)| {
            (!is_token && subtypes.iter().any(|subtype| subtype == "merfolk")).then_some(controller)
        })
        .collect::<std::collections::BTreeSet<_>>()
        .into_iter()
        .collect()
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_tapped_merfolk_group_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_nontoken_merfolk_tap_controllers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_captured_counter_untap_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(player_stat_untap_target_schema, module)?)?;
    module.add_function(wrap_pyfunction!(validate_player_stat_untap_deltas, module)?)?;
    module.add_function(wrap_pyfunction!(validate_stat_untap_subtypes, module)?)?;
    module.add_function(wrap_pyfunction!(encode_player_stat_untap, module)?)?;
    module.add_function(wrap_pyfunction!(player_stat_untap_receivers, module)?)?;
    module.add_function(wrap_pyfunction!(decode_player_stat_untap, module)?)?;
    module.add_function(wrap_pyfunction!(
        player_stat_untap_node_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        player_stat_untap_program_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(characteristic_public_receiver, module)?)?;
    module.add_function(wrap_pyfunction!(compile_controller_stat_untap, module)?)?;
    module.add_function(wrap_pyfunction!(compile_fixed_public_stat_set, module)?)?;
    Ok(())
}
