use crate::paired_counter_sets as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyMapping, PyString, PyTuple};
use std::collections::{BTreeSet, HashSet};

#[pyfunction]
fn paired_planeswalker_loyalty_spec(text: &str) -> Option<(i64, i64)> {
    rules::paired_loyalty_grammar_with_amount(text)
}

#[pyfunction]
fn paired_planeswalker_loyalty_version(text: &str) -> Option<i64> {
    rules::paired_loyalty_grammar(text)
}

#[pyfunction]
fn paired_planeswalker_loyalty_includes_source(
    effect: &Bound<'_, PyAny>,
    source_ref: &str,
    version_key: &str,
) -> PyResult<bool> {
    let invalid = || {
        PyValueError::new_err(
            "Paired loyalty requires both fixed controlled sets and the original source",
        )
    };
    let fields = ["op", "source", "set", "counter", "amount", version_key];
    let Ok(mapping) = effect.cast::<PyMapping>() else {
        return Err(invalid());
    };
    if mapping.len()? != fields.len()
        || !fields
            .into_iter()
            .try_fold(true, |present, key| -> PyResult<bool> {
                Ok(present && effect.contains(key)?)
            })?
        || !mapping.get_item("op")?.eq("place_counters_on_set")?
        || !mapping.get_item("source")?.eq(source_ref)?
        || !mapping.get_item("counter")?.eq("+1/+1")?
    {
        return Err(invalid());
    }
    let amount = mapping.get_item("amount")?;
    let version = mapping.get_item(version_key)?;
    if !amount.is_exact_instance_of::<PyInt>()
        || !amount.gt(0)?
        || !version.is_exact_instance_of::<PyInt>()
    {
        return Err(invalid());
    }
    version
        .extract::<i64>()
        .ok()
        .and_then(rules::includes_source)
        .ok_or_else(invalid)
}

#[pyfunction]
fn counter_pair_source_exclusion(include: bool, battlefield: bool, same_incarnation: bool) -> bool {
    rules::exclude_source(include, battlefield, same_incarnation)
}

#[pyfunction]
fn counter_pair_source_authority(
    identity: &Bound<'_, PyAny>,
    include: &Bound<'_, PyAny>,
    source_ref: &Bound<'_, PyAny>,
    counter: &str,
    amount: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    if !include.is_exact_instance_of::<PyBool>() {
        return Ok(false);
    }
    if identity.is_none() {
        return Ok(!include.is_truthy()?);
    }
    let Ok(pair) = identity.cast::<PyTuple>() else {
        return Ok(false);
    };
    if pair.len() != 2
        || source_ref.is_none()
        || counter != "+1/+1"
        || !amount.is_exact_instance_of::<PyInt>()
        || !amount.gt(0)?
    {
        return Ok(false);
    }
    Ok(pair.iter().all(|value| {
        value.is_exact_instance_of::<PyString>() && value.is_truthy().unwrap_or(false)
    }))
}

#[pyfunction]
fn source_and_controlled_subtype_counter_parts(text: &str) -> Option<(String, String)> {
    rules::source_and_subtype(text).map(|(source, subtype)| (source.to_owned(), subtype.to_owned()))
}

#[pyfunction]
fn controller_fifth_draw_body(text: &str) -> Option<&str> {
    let prefix = "whenever you draw your fifth card each turn, ";
    let (beginning, body) = text.split_at_checked(prefix.len())?;
    (beginning.eq_ignore_ascii_case(prefix) && !body.is_empty()).then_some(body)
}

#[pyfunction]
fn source_and_controlled_subtype_hand_pump_parts(text: &str) -> Option<(&str, &str)> {
    text.strip_suffix(" you control each get +x/+x until end of turn, where x is the number of cards in your hand.")?
        .rsplit_once(" and ")
}

fn nonempty_text(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyString>() && value.is_truthy()?)
}

#[pyfunction]
fn validate_counter_set_header(
    effect: &Bound<'_, PyMapping>,
    expected: &str,
    scoped: Vec<String>,
) -> PyResult<()> {
    let present = effect
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect::<BTreeSet<_>>();
    let required = ["op", "source", "set", "counter", "amount"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    let allowed = required
        .iter()
        .cloned()
        .chain(["reason".into(), "_replacement_selections".into()])
        .chain(scoped)
        .collect::<BTreeSet<_>>();
    let unknown = present.difference(&allowed).cloned().collect::<Vec<_>>();
    if !unknown.is_empty() {
        return Err(PyValueError::new_err(format!(
            "Counter-set effect has unknown fields: {}",
            unknown.join(", ")
        )));
    }
    let missing = required.difference(&present).cloned().collect::<Vec<_>>();
    if !missing.is_empty() {
        return Err(PyValueError::new_err(format!(
            "Counter-set effect is missing fields: {}",
            missing.join(", ")
        )));
    }
    if !effect.get_item("op")?.eq(expected)? {
        return Err(PyValueError::new_err(
            "Counter-set operation is unsupported",
        ));
    }
    Ok(())
}

#[pyfunction]
fn validate_counter_set_resolved_fields(
    source: &Bound<'_, PyAny>,
    reason: &Bound<'_, PyAny>,
    selections: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if !nonempty_text(source)? {
        return Err(PyValueError::new_err(
            "Counter-set placement requires one nonempty source reference",
        ));
    }
    if !reason.is_none() && !nonempty_text(reason)? {
        return Err(PyValueError::new_err(
            "Counter-set reason must be a nonempty string",
        ));
    }
    if !selections.is_instance_of::<PyTuple>() && !selections.is_instance_of::<PyList>() {
        return Err(PyValueError::new_err(
            "Counter-set replacement selections must be an array",
        ));
    }
    Ok(())
}

#[pyfunction]
fn validate_counter_set_actor_and_reason(
    actor: &Bound<'_, PyAny>,
    counter: &str,
    reason: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if counter.is_empty() || !nonempty_text(actor)? || !nonempty_text(reason)? {
        return Err(PyValueError::new_err(
            "Counter-set intents require actor, counter, and reason",
        ));
    }
    Ok(())
}

#[pyfunction]
fn validate_counter_set_price_and_source(
    amount: &Bound<'_, PyAny>,
    source: &Bound<'_, PyAny>,
    excluding: bool,
) -> PyResult<()> {
    if !amount.eq("existing_named_counter_count")?
        && (!amount.is_exact_instance_of::<PyInt>() || !amount.gt(0)?)
    {
        return Err(PyValueError::new_err(
            "Counter-set intent amount must be a positive exact integer",
        ));
    }
    if !source.is_none() && !nonempty_text(source)? {
        return Err(PyValueError::new_err(
            "Counter-set intent source must be a nonempty reference",
        ));
    }
    if excluding && source.is_none() {
        return Err(PyValueError::new_err(
            "Source-excluding counter sets require a source",
        ));
    }
    Ok(())
}

#[pyfunction]
fn unique_counter_set_snapshot(object_ids: Vec<String>, incarnations: Vec<String>) -> bool {
    object_ids.iter().collect::<HashSet<_>>().len() == object_ids.len()
        && incarnations.iter().collect::<HashSet<_>>().len() == incarnations.len()
}

#[pyfunction]
fn retained_counter_set_origin<'py>(
    original: &Bound<'py, PyAny>,
    reference: &str,
    label: &str,
) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)> {
    let invalid = || {
        PyValueError::new_err(format!(
            "{label} lost the original resolving source identity"
        ))
    };
    if original.is_none() || !original.getattr("card_ref")?.eq(reference)? {
        return Err(invalid());
    }
    let object_id = original.getattr("object_id")?;
    if object_id.is_none() {
        return Err(invalid());
    }
    Ok((object_id, original.getattr("logical_object_id")?))
}

#[pyfunction]
fn named_counter_set_route(amount: &Bound<'_, PyAny>, special_recipient: bool) -> PyResult<bool> {
    if amount.is_exact_instance_of::<PyInt>() {
        return Ok(false);
    }
    if special_recipient || !amount.eq("existing_named_counter_count")? {
        return Err(PyValueError::new_err("Unsupported counter-set amount"));
    }
    Ok(true)
}

fn wire_keys(effect: &Bound<'_, PyAny>) -> PyResult<BTreeSet<String>> {
    Ok(effect
        .cast::<PyMapping>()?
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect())
}

fn get<'py>(effect: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    effect.call_method1("get", (key,))
}

fn literal_ref(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(nonempty_text(value)? && !value.extract::<String>()?.starts_with('$'))
}

fn exact_one(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyInt>() && value.eq(1)?)
}

fn closed_fields(effect: &Bound<'_, PyAny>, expected: &[&str]) -> PyResult<bool> {
    Ok(wire_keys(effect)? == expected.iter().copied().map(str::to_owned).collect())
}

#[pyfunction]
fn project_paired_source_target_counter_batch<'py>(
    effect: &Bound<'py, PyAny>,
    bound: bool,
    version_key: &str,
    source_key: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let fields = [
        "op",
        "card",
        "placements",
        "source",
        version_key,
        source_key,
    ];
    let actual = wire_keys(effect)?;
    let all_fields = fields.iter().all(|key| actual.contains(*key));
    if !all_fields
        || !bound && actual.len() != fields.len()
        || !effect.get_item("op")?.eq("place_counter_batch")?
        || !exact_one(&effect.get_item(version_key)?)?
    {
        return Err(PyValueError::new_err(
            "The paired counter batch requires its exact versioned fields",
        ));
    }
    let target = effect.get_item("card")?;
    let paired = effect.get_item(source_key)?;
    let source = effect.get_item("source")?;
    if bound {
        if !literal_ref(&target)?
            || !paired.is_none()
                && (!literal_ref(&paired)? || paired.eq(&target)? || !paired.eq(&source)?)
        {
            return Err(PyValueError::new_err(
                "The paired counter batch requires the resolved other creature and optional original source",
            ));
        }
    } else if !target.eq("$target.0")?
        || !paired.eq("$source.zone_object")?
        || !source.eq("$source")?
    {
        return Err(PyValueError::new_err(
            "The paired counter batch requires its original two subject bindings",
        ));
    }
    let invalid = || {
        PyValueError::new_err(
            "The paired placement requires exactly one +1/+1 and one lifelink counter for each subject",
        )
    };
    let placements = effect.get_item("placements")?;
    if !(placements.is_instance_of::<PyList>() || placements.is_instance_of::<PyTuple>())
        || placements.len()? != 2
    {
        return Err(invalid());
    }
    for (index, expected) in ["+1/+1", "lifelink"].into_iter().enumerate() {
        let row = placements.get_item(index)?;
        if row.cast::<PyMapping>().is_err()
            || !closed_fields(&row, &["counter", "amount"])?
            || !row.get_item("counter")?.eq(expected)?
            || !exact_one(&row.get_item("amount")?)?
        {
            return Err(invalid());
        }
    }
    let projected = PyDict::new(effect.py());
    for key in effect.cast::<PyMapping>()?.keys()?.try_iter()? {
        let key = key?;
        if !key.eq(version_key)? && !key.eq(source_key)? {
            projected.set_item(&key, effect.get_item(&key)?)?;
        }
    }
    Ok(projected)
}

#[pyfunction]
fn controlled_nonflying_counter_attachment(
    effect: &Bound<'_, PyAny>,
    canonical: &Bound<'_, PyAny>,
    freeze: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    if !get(effect, "op")?.eq("place_counters_on_set")? {
        return Ok(false);
    }
    let affected = get(effect, "set")?;
    if affected.cast::<PyMapping>().is_err() {
        return Ok(false);
    }
    let query = get(&affected, "query")?;
    if query.cast::<PyMapping>().is_err() || !get(&query, "keywords_none")?.is_truthy()? {
        return Ok(false);
    }
    if !closed_fields(effect, &["op", "source", "set", "counter", "amount"])?
        || !effect.get_item("source")?.eq("$source")?
        || !effect.get_item("counter")?.eq("flying")?
        || !exact_one(&effect.get_item("amount")?)?
        || !freeze
            .call1((affected,))?
            .eq(freeze.call1((canonical.call0()?.call_method0("to_dict")?,))?)?
    {
        return Err(PyValueError::new_err(
            "A negative keyword counter set requires one flying counter on each controlled creature without flying",
        ));
    }
    Ok(true)
}

#[pyfunction]
fn counter_receipt_represents_original_set(
    effect: &Bound<'_, PyAny>,
    canonical: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    Ok(effect.cast::<PyMapping>().is_ok()
        && get(effect, "op")?.eq("place_counters_on_set")?
        && get(effect, "counter")?.eq("+1/+1")?
        && exact_one(&get(effect, "amount")?)?
        && get(effect, "set")?.eq(canonical.call0()?)?)
}

#[pyfunction]
fn source_power_combat_binding_matches(
    binding: &Bound<'_, PyAny>,
    expected: &str,
) -> PyResult<bool> {
    if !binding.is_exact_instance_of::<PyString>() {
        return Ok(false);
    }
    let text = binding.extract::<String>()?;
    Ok(text == expected
        || text
            .strip_suffix(expected)
            .is_some_and(|prefix| prefix.ends_with(':')))
}

#[pyfunction]
fn counter_set_scalar_replacement<'py>(
    effect: &Bound<'py, PyDict>,
    expected: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyDict>> {
    let projected = effect.copy()?;
    projected.set_item("amount", 2_i64)?;
    let declared = expected.copy()?;
    declared.set_item("amount", 2_i64)?;
    if !projected.eq(declared)? {
        return Err(PyValueError::new_err(
            "Source-power counters require their exact controlled creature recipients",
        ));
    }
    Ok(projected)
}

#[pyfunction]
fn paired_counter_source_and_subtype_fields(
    effect: &Bound<'_, PyAny>,
    source_ref: &str,
    version_key: &str,
) -> PyResult<bool> {
    Ok(effect.cast::<PyMapping>().is_ok()
        && closed_fields(
            effect,
            &["op", "source", "set", "counter", "amount", version_key],
        )?
        && effect.get_item("op")?.eq("place_counters_on_set")?
        && effect.get_item("source")?.eq(source_ref)?
        && effect.get_item("counter")?.eq("+1/+1")?
        && exact_one(&effect.get_item("amount")?)?
        && exact_one(&effect.get_item(version_key)?)?)
}

#[pyfunction]
fn source_power_counter_followup_is_closed(
    counter: &Bound<'_, PyAny>,
    haste: &Bound<'_, PyAny>,
    expected: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    Ok(counter.get_item("op")?.eq("place_counters")? && haste.eq(expected)?)
}

#[pyfunction]
fn source_power_combat_counter_target_fields(
    effect: &Bound<'_, PyAny>,
    actual: &Bound<'_, PyAny>,
    expected: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let Some(first) = (effect.len()? > 0)
        .then(|| effect.get_item(0))
        .transpose()?
    else {
        return Ok(false);
    };
    Ok(get(&first, "op")?.eq("place_counters")?
        && actual.eq(expected)?
        && actual.get_item("count")?.is_exact_instance_of::<PyInt>()
        && actual
            .get_item("source_exclusion")?
            .is_exact_instance_of::<PyBool>()
        && actual.get_item("source_exclusion")?.is_truthy()?)
}

#[pyfunction]
fn closed_source_subtype_program(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(program.getattr("effects")?.len()? == 1
        && program.getattr("event")?.eq("artifact.graveyard")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("event_condition")?.is_none()
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && !program
            .getattr("coverage")?
            .contains("one_or_more_event_batch")?)
}

#[pyfunction]
fn source_power_combat_counter_program_scope(
    program: &Bound<'_, PyAny>,
    condition_matches: bool,
) -> PyResult<bool> {
    Ok(condition_matches
        && program.getattr("event")?.eq("step.begin")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("effects")?.is_truthy()?
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && program
            .getattr("ability_id")?
            .extract::<String>()?
            .starts_with("trigger:"))
}

#[pyfunction]
fn fixed_counter_keyword_sequence_width(
    schema: &Bound<'_, PyAny>,
    counter: &Bound<'_, PyAny>,
) -> PyResult<Option<usize>> {
    if !get(counter, "op")?.eq("place_counters")? || schema.is_none() {
        return Ok(None);
    }
    let types = get(schema, "types_any")?;
    if !types
        .extract::<Vec<String>>()
        .is_ok_and(|types| types == ["creature"])
    {
        return Ok(None);
    }
    if get(schema, "controller_relation")?.eq("you")? {
        return Ok(Some(4));
    }
    if !closed_fields(schema, &["zones", "categories", "types_any", "count"])?
        || !get(schema, "zones")?
            .extract::<Vec<String>>()
            .is_ok_and(|zones| zones == ["battlefield"])
        || !get(schema, "categories")?
            .extract::<Vec<String>>()
            .is_ok_and(|categories| categories == ["permanent"])
        || !get(schema, "count")?.is_exact_instance_of::<PyInt>()
        || !get(schema, "count")?.eq(1)?
        || !get(counter, "counter")?.eq("+1/+1")?
    {
        return Ok(None);
    }
    Ok(Some(5))
}

#[pyfunction]
fn native_target_land_count_counter_grant(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "Put X +1/+1 counters on target creature, where X is the number of lands you control. ",
            "It gains trample until end of turn."
        ))
}

#[pyfunction]
fn native_artifact_creature_or_vehicle_counter_receiver(phrase: &str) -> bool {
    phrase.eq_ignore_ascii_case("artifact creature and/or vehicle you control")
}

#[pyfunction]
fn counter_set_excluded_creature_color(subject: &str) -> Option<&'static str> {
    rules::excluded_creature_color(subject)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        counter_set_excluded_creature_color,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(paired_planeswalker_loyalty_spec, module)?)?;
    module.add_function(wrap_pyfunction!(
        paired_planeswalker_loyalty_version,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        paired_planeswalker_loyalty_includes_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(counter_pair_source_exclusion, module)?)?;
    module.add_function(wrap_pyfunction!(counter_pair_source_authority, module)?)?;
    module.add_function(wrap_pyfunction!(
        source_and_controlled_subtype_counter_parts,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(controller_fifth_draw_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        source_and_controlled_subtype_hand_pump_parts,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(validate_counter_set_header, module)?)?;
    module.add_function(wrap_pyfunction!(
        validate_counter_set_resolved_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        validate_counter_set_actor_and_reason,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        validate_counter_set_price_and_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(unique_counter_set_snapshot, module)?)?;
    module.add_function(wrap_pyfunction!(retained_counter_set_origin, module)?)?;
    module.add_function(wrap_pyfunction!(named_counter_set_route, module)?)?;
    module.add_function(wrap_pyfunction!(
        project_paired_source_target_counter_batch,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        controlled_nonflying_counter_attachment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        counter_receipt_represents_original_set,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_power_combat_binding_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(counter_set_scalar_replacement, module)?)?;
    module.add_function(wrap_pyfunction!(
        paired_counter_source_and_subtype_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_power_counter_followup_is_closed,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_power_combat_counter_target_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(closed_source_subtype_program, module)?)?;
    module.add_function(wrap_pyfunction!(
        fixed_counter_keyword_sequence_width,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_target_land_count_counter_grant,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_artifact_creature_or_vehicle_counter_receiver,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_power_combat_counter_program_scope,
        module
    )?)?;
    Ok(())
}
