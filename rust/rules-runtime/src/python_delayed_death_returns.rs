use crate::delayed_death_returns::{self as delayed, DeathOccurrence, DeathScope};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyMapping, PyString, PyTuple};
use std::collections::HashSet;

const CONTROLLED: &str = "controlled_death_delayed_observer";
const OTHER: &str = "other_death_owner_hand_observer";
const OTHER_MULTICOLOR: &str = "other_multicolored_death_owner_hand_v1";

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

fn exact_string(value: &Bound<'_, PyAny>) -> Option<String> {
    value
        .is_exact_instance_of::<PyString>()
        .then(|| value.extract::<String>().ok())
        .flatten()
}

#[pyfunction]
fn delayed_owner_hand_subject(text: &str) -> Option<String> {
    delayed::paid_owner_hand(text).map(str::to_owned)
}

#[pyfunction]
fn delayed_target_death_activation(text: &str, sacrifice: bool) -> Option<bool> {
    delayed::death_activation(text, sacrifice)
}

#[pyfunction]
fn delayed_death_node_text(text: &str) -> Option<(&'static str, String)> {
    delayed::delayed_death_node(text).map(|(mode, subject)| (mode, subject.to_owned()))
}

#[pyfunction]
fn delayed_object_action_text(text: &str) -> Option<(&'static str, String, &'static str)> {
    delayed::object_action(text)
        .map(|(action, subject, timing)| (action, subject.to_owned(), timing))
}

#[pyfunction]
fn delayed_object_reference(
    subject: &str,
    variant: &str,
    event: &str,
    named_source: bool,
    damage_variant: &str,
) -> Option<&'static str> {
    delayed::object_reference(subject, variant, event, named_source, damage_variant)
}

#[pyfunction]
fn delayed_counter_text(text: &str, event: &str, variant: &str) -> Option<(String, &'static str)> {
    delayed::counter_text(text, event, variant)
}

#[pyfunction]
fn delayed_fixed_source_action(
    event: &str,
    variant: &str,
    normalized: &str,
) -> Option<&'static str> {
    match (event, variant, normalized) {
        ("damage.dealt.self", "source_combat_damage_player", "convert it at end of combat.") => {
            Some("convert")
        }
        (
            "creature.attacks",
            "public_attack_a_creature_you_control",
            "it phases out at end of combat" | "it phases out at end of combat.",
        ) => Some("phase-out"),
        _ => None,
    }
}

fn condition_leaf<'py>(
    py: Python<'py>,
    field: &str,
    op: &str,
    value: impl IntoPyObject<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    result.set_item("field", field)?;
    result.set_item("op", op)?;
    result.set_item("value", value)?;
    Ok(result)
}

#[pyfunction]
fn delayed_other_owner_hand_condition(
    py: Python<'_>,
    multicolor: bool,
) -> PyResult<Bound<'_, PyDict>> {
    let qualifier = if multicolor {
        condition_leaf(py, "colors", "count_gte", 2)?
    } else {
        condition_leaf(py, "token", "eq", false)?
    };
    let conditions = PyDict::new(py);
    conditions.set_item(
        "all",
        PyList::new(
            py,
            [
                condition_leaf(py, "types", "contains_any", PyList::new(py, ["creature"])?)?,
                condition_leaf(py, "previous_controller", "eq", "$source.controller")?,
                qualifier,
                condition_leaf(
                    py,
                    "card_object_identity",
                    "ne",
                    "$source.logical_object_id",
                )?,
            ],
        )?,
    )?;
    Ok(conditions)
}

fn is_multicolor_death_context(context: &Bound<'_, PyAny>) -> PyResult<bool> {
    let version = field(context, OTHER_MULTICOLOR)?;
    Ok(version.is_exact_instance_of::<PyInt>() && version.eq(1i64)?)
}

fn has_multiple_public_colors(facts: &Bound<'_, PyAny>) -> PyResult<bool> {
    let colors = field(facts, "colors")?;
    if !colors.is_instance_of::<PyList>() && !colors.is_instance_of::<PyTuple>() {
        return Ok(false);
    }
    let mut seen = HashSet::new();
    for color in colors.try_iter()? {
        let Some(color) = exact_string(&color?) else {
            return Ok(false);
        };
        if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G") || !seen.insert(color) {
            return Ok(false);
        }
    }
    Ok(seen.len() >= 2)
}

#[pyfunction]
fn delayed_other_multicolor_copy_matches(item: &Bound<'_, PyAny>) -> PyResult<bool> {
    let context = item.getattr("context")?;
    Ok(is_multicolor_death_context(&context)?
        && item.getattr("kind")?.eq("triggered_ability_copy")?
        && exact_string(&field(&context, "copied_from_stack")?).is_some_and(|key| !key.is_empty()))
}

fn owned_scope(scope: DeathScope) -> &'static str {
    match scope {
        DeathScope::SourceHand => "source-hand",
        DeathScope::OtherHand => "other-hand",
        DeathScope::OtherMulticolorHand => "other-multicolor-hand",
        DeathScope::ControlledBattlefield => "controlled-battlefield",
    }
}

#[pyfunction]
#[pyo3(signature = (controlled, other, source_hand, multicolor = false))]
fn delayed_return_program_mode(
    controlled: bool,
    other: bool,
    source_hand: bool,
    multicolor: bool,
) -> PyResult<Option<&'static str>> {
    if multicolor && (controlled || other) || controlled && other {
        return Err(PyValueError::new_err(
            "Delayed death return has conflicting source and destination scopes",
        ));
    }
    Ok(delayed::death_scope(controlled, other, source_hand, multicolor).map(owned_scope))
}

#[pyfunction]
fn delayed_return_program_has_scope(
    program: &Bound<'_, PyAny>,
    mode: &str,
    condition_matches: bool,
) -> PyResult<bool> {
    let Some(scope) = DeathScope::read(mode) else {
        return Ok(false);
    };
    if !condition_matches
        || !program.getattr("event")?.eq(scope.event())?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || program.getattr("effects")?.len()? != 1
    {
        return Ok(false);
    }
    if scope == DeathScope::OtherMulticolorHand {
        let limit = program
            .getattr("event_condition")?
            .get_item("all")?
            .get_item(2)?
            .get_item("value")?;
        if !limit.is_exact_instance_of::<PyInt>() {
            return Ok(false);
        }
    }
    Ok(scope == DeathScope::SourceHand
        || (program.getattr("trigger_limit")?.is_none()
            && program
                .getattr("coverage")?
                .contains("current_ability_fragment_required")?))
}

#[pyfunction]
fn validate_delayed_death_occurrence(
    item: &Bound<'_, PyAny>,
    controlled: bool,
) -> PyResult<String> {
    let invalid =
        || PyValueError::new_err("Delayed death return lost its original battlefield occurrence");
    let context = item.getattr("context")?;
    let multicolor = is_multicolor_death_context(&context)?;
    if context.contains(OTHER_MULTICOLOR)?
        && (!multicolor || controlled || !context.contains(OTHER)?)
    {
        return Err(invalid());
    }
    let scope = if controlled {
        DeathScope::ControlledBattlefield
    } else if multicolor {
        DeathScope::OtherMulticolorHand
    } else if context.contains(OTHER)? {
        DeathScope::OtherHand
    } else {
        DeathScope::SourceHand
    };
    let source_obj = item.getattr("source_object_id")?;
    let source = exact_string(&field(&context, "source_logical_object_id")?).ok_or_else(invalid)?;
    let death = exact_string(&field(&context, "card_object_identity")?).ok_or_else(invalid)?;
    if (!item.getattr("kind")?.eq("triggered_ability")?
        && !delayed_other_multicolor_copy_matches(item)?)
        || !field(&context, "event")?.eq("permanent.graveyard")?
        || !field(&context, "from")?.eq("battlefield")?
        || !field(&context, "to")?.eq("graveyard")?
        || !source_obj.is_truthy()?
        || source.is_empty()
        || death.is_empty()
    {
        return Err(invalid());
    }
    if scope == DeathScope::SourceHand {
        if source != death {
            return Err(PyValueError::new_err(
                "Delayed owner-hand return lost its original source death",
            ));
        }
        return source_obj.extract::<String>();
    }
    let observer_key = if controlled { CONTROLLED } else { OTHER };
    let observer = exact_string(&field(&context, observer_key)?);
    let resolver = item.getattr("controller")?.extract::<String>()?;
    let previous = exact_string(&field(&context, "previous_controller")?);
    let copied = field(&context, "copied_from_stack")?;
    let types = context.call_method1("get", ("types", ()))?;
    let token = field(&context, "token")?;
    let input = DeathOccurrence {
        source: &source,
        death: &death,
        observer: observer.as_deref(),
        resolver: &resolver,
        previous_controller: previous.as_deref(),
        copied: copied.is_truthy()? && (controlled || exact_string(&copied).is_some()),
        nontoken: token.is_exact_instance_of::<PyBool>() && !token.is_truthy()?,
        multicolored: multicolor
            && token.is_exact_instance_of::<PyBool>()
            && has_multiple_public_colors(&context)?,
        creature: types.contains("creature")?,
    };
    if matches!(
        scope,
        DeathScope::OtherHand | DeathScope::OtherMulticolorHand
    ) && (source.rsplit_once('@').map(|(physical, _)| physical)
        != Some(source_obj.extract::<String>()?.as_str())
        || item.getattr("targets")?.is_truthy()?)
    {
        return Err(invalid());
    }
    if !delayed::death_role(scope, input) {
        return Err(PyValueError::new_err(
            "Delayed death return lost its original observer or accepted creature death",
        ));
    }
    Ok(death
        .rsplit_once('@')
        .map(|(object_id, _)| object_id)
        .unwrap_or("")
        .to_owned())
}

#[pyfunction]
fn delayed_return_arrival_matches(
    facts: &Bound<'_, PyAny>,
    row: &Bound<'_, PyAny>,
    object_id: &str,
) -> PyResult<bool> {
    Ok(row.getattr("object_id")?.eq(object_id)?
        && row.getattr("reference")?.eq(field(facts, "card")?)?
        && row.getattr("owner")?.eq(field(facts, "owner")?)?
        && row
            .getattr("zone_change_counter")?
            .eq(field(facts, "card_zone_change_counter")?)?)
}

#[pyfunction]
fn death_arrival_identity_valid(
    object_id: &Bound<'_, PyAny>,
    reference: &Bound<'_, PyAny>,
    owner: &Bound<'_, PyAny>,
    counter: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    Ok([object_id, reference, owner].into_iter().all(|value| {
        exact_string(value).is_some_and(|text| !text.is_empty() && text.trim() == text)
    }) && counter.is_exact_instance_of::<PyInt>()
        && counter.ge(1)?)
}

#[pyfunction]
fn death_arrival_card_matches(row: &Bound<'_, PyAny>, card: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(!card.is_none()
        && card.getattr("ref")?.eq(row.getattr("reference")?)?
        && card.getattr("zone")?.eq("graveyard")?
        && card
            .getattr("zone_change_counter")?
            .eq(row.getattr("zone_change_counter")?)?
        && card.getattr("owner")?.eq(row.getattr("owner")?)?
        && card.getattr("is_card_object")?.is_truthy()?
        && !card.getattr("is_token")?.is_truthy()?)
}

/// Keep the physical arrival order of a merged permanent. A same-reference
/// graveyard reentry, a token and a departed owner's card all miss the link.
#[pyfunction]
pub(crate) fn current_death_arrival_cards<'py>(
    host: &Bound<'py, PyAny>,
    arrivals: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let cards = host.getattr("state")?.getattr("cards")?;
    let active = host.getattr("active_seats")?;
    let mut current = Vec::new();
    for row in arrivals.try_iter()? {
        let row = row?;
        let id = row.getattr("object_id")?;
        let card = cards.call_method1("get", (&id,))?;
        if death_arrival_card_matches(&row, &card)?
            && card.getattr("object_id")?.eq(&id)?
            && active.contains(row.getattr("owner")?)?
        {
            current.push(card);
        }
    }
    PyTuple::new(host.py(), current)
}

#[pyfunction]
fn decode_death_arrival_rows<'py>(
    value: &Bound<'py, PyAny>,
    factory: &Bound<'py, PyAny>,
) -> PyResult<Vec<Bound<'py, PyAny>>> {
    use pyo3::types::{PyList, PyTuple};
    if !value.is_instance_of::<PyList>() && !value.is_instance_of::<PyTuple>() {
        return Err(PyValueError::new_err(
            "Death return requires its sealed arrivals",
        ));
    }
    let rows = value
        .try_iter()?
        .map(|row| factory.call1((row?,)))
        .collect::<PyResult<Vec<_>>>()?;
    let mut seen = HashSet::with_capacity(rows.len());
    for row in &rows {
        if !seen.insert(row.getattr("object_id")?.extract::<String>()?) {
            return Err(PyValueError::new_err(
                "Death return cannot repeat a physical arrival",
            ));
        }
    }
    Ok(rows)
}

#[pyfunction]
fn death_arrival_mapping_has_required_keys(row: &Bound<'_, PyAny>) -> PyResult<bool> {
    let Ok(mapping) = row.cast::<PyMapping>() else {
        return Ok(false);
    };
    Ok(mapping.len()? == 4
        && ["object_id", "reference", "zone_change_counter", "owner"]
            .into_iter()
            .try_fold(true, |found, key| -> PyResult<bool> {
                Ok(found && row.contains(key)?)
            })?)
}

#[pyfunction]
fn committed_death_parts<'py>(
    occurrence: &Bound<'py, PyAny>,
    parts: &Bound<'py, PyAny>,
) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let group = occurrence.getattr("composition")?;
    let mut arrivals = Vec::new();
    if group.is_none() {
        arrivals.push(occurrence.clone());
    } else {
        let invalid = || {
            PyValueError::new_err(
                "Death return requires the complete committed composition departures",
            )
        };
        if !group.getattr("permanent_departure")?.is_truthy()?
            || parts.len()? != group.getattr("member_count")?.extract::<usize>()?
        {
            return Err(invalid());
        }
        let parent = group.getattr("parent")?;
        for part in parts.try_iter()? {
            let part = part?;
            let composition = part.getattr("composition")?;
            if composition.is_none()
                || !composition.getattr("physical_arrival")?.is_truthy()?
                || !composition.getattr("parent")?.eq(&parent)?
            {
                return Err(invalid());
            }
            arrivals.push(part);
        }
    }
    let mut eligible = Vec::new();
    for arrival in arrivals {
        if arrival.getattr("destination")?.eq("graveyard")?
            && arrival.getattr("card_object")?.is_truthy()?
            && !arrival.getattr("token")?.is_truthy()?
        {
            eligible.push(arrival);
        }
    }
    Ok(eligible)
}

#[pyfunction]
fn validate_death_arrival_instruction(
    effect: &Bound<'_, PyAny>,
    expected: &Bound<'_, PyAny>,
    version_field: &str,
    known_instruction: bool,
) -> PyResult<bool> {
    use pyo3::types::{PyList, PyTuple};
    if !known_instruction {
        return Ok(false);
    }
    let keys = |value: &Bound<'_, PyAny>| -> PyResult<HashSet<String>> {
        Ok(value
            .cast::<PyMapping>()?
            .keys()?
            .extract::<Vec<String>>()?
            .into_iter()
            .collect())
    };
    let actual = keys(effect)?;
    let required = keys(expected)?;
    if !required.is_subset(&actual)
        || actual.difference(&required).any(|key| {
            !matches!(
                key.as_str(),
                "_replacement_selections" | "_runtime_source" | "_aura_target_refs"
            )
        })
    {
        return Ok(false);
    }
    let version = effect.get_item(version_field)?;
    let source = exact_string(&effect.get_item("source")?);
    let selections = effect.call_method1(
        "get",
        ("_replacement_selections", PyTuple::empty(effect.py())),
    )?;
    Ok(version.is_exact_instance_of::<PyInt>()
        && version.eq(expected.get_item(version_field)?)?
        && source.is_some_and(|text| !text.is_empty() && !text.starts_with('$'))
        && (selections.is_instance_of::<PyList>() || selections.is_instance_of::<PyTuple>()))
}

#[pyfunction]
fn death_arrival_aura_selections_match(
    selections: &Bound<'_, PyAny>,
    arrivals: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let Ok(mapping) = selections.cast::<PyMapping>() else {
        return Ok(false);
    };
    let ids = arrivals
        .try_iter()?
        .map(|row| row?.getattr("object_id")?.extract::<String>())
        .collect::<PyResult<HashSet<_>>>()?;
    for key in mapping.keys()?.try_iter()? {
        let key = key?;
        if !key
            .extract::<String>()
            .ok()
            .is_some_and(|id| ids.contains(&id))
            || !exact_string(&mapping.get_item(key)?).is_some_and(|value| !value.is_empty())
        {
            return Ok(false);
        }
    }
    Ok(true)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(delayed_owner_hand_subject, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_target_death_activation, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_death_node_text, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_object_action_text, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_object_reference, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_counter_text, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_fixed_source_action, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_return_program_mode, module)?)?;
    module.add_function(wrap_pyfunction!(
        delayed_other_owner_hand_condition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        delayed_other_multicolor_copy_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(delayed_return_program_has_scope, module)?)?;
    module.add_function(wrap_pyfunction!(validate_delayed_death_occurrence, module)?)?;
    module.add_function(wrap_pyfunction!(delayed_return_arrival_matches, module)?)?;
    module.add_function(wrap_pyfunction!(death_arrival_identity_valid, module)?)?;
    module.add_function(wrap_pyfunction!(death_arrival_card_matches, module)?)?;
    module.add_function(wrap_pyfunction!(decode_death_arrival_rows, module)?)?;
    module.add_function(wrap_pyfunction!(
        death_arrival_mapping_has_required_keys,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(committed_death_parts, module)?)?;
    module.add_function(wrap_pyfunction!(
        validate_death_arrival_instruction,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        death_arrival_aura_selections_match,
        module
    )?)?;
    Ok(())
}
