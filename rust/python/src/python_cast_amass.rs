use crate::cast_amass as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PyMapping, PyString, PyTuple};
use std::collections::BTreeSet;

const FIELD: &str = "cast_amass_version";
const RECEIPT: &str = "_cast_amass_receipt";
const STAGE: &str = "_amass_stage";

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

fn exact_text(value: &Bound<'_, PyAny>) -> Option<String> {
    value
        .is_exact_instance_of::<PyString>()
        .then(|| value.extract::<String>().ok())
        .flatten()
}

fn known_ref(value: &Bound<'_, PyAny>) -> bool {
    exact_text(value).is_some_and(|value| !value.is_empty() && !value.starts_with('$'))
}

fn is_positive(value: &Bound<'_, PyAny>, allow_zero: bool) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyInt>()
        && if allow_zero {
            value.ge(0)?
        } else {
            value.gt(0)?
        })
}

fn fields(value: &Bound<'_, PyAny>) -> PyResult<BTreeSet<String>> {
    Ok(value
        .cast::<PyMapping>()?
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect())
}

#[pyfunction]
fn parse_fixed_amass<'py>(
    value: &str,
    decimal: &Bound<'py, PyAny>,
) -> PyResult<Option<(String, String)>> {
    let Some((subtype, count)) = rules::fixed_body(value) else {
        return Ok(None);
    };
    let words = count.to_lowercase();
    let valid = rules::fixed_count_word(&words) || decimal.call1((count,))?.is_truthy()?;
    Ok(valid.then(|| (subtype.to_owned(), count.to_owned())))
}

#[pyfunction]
fn parse_cast_amass(value: &str) -> Option<String> {
    rules::cast_body(value).map(str::to_owned)
}

#[pyfunction]
fn amass_subtype_surfaces(value: &str) -> Vec<String> {
    rules::subtype_surfaces(value)
}

#[pyfunction]
fn plural_amass_surface(value: &str) -> (String, &'static str) {
    let (stem, suffix) = rules::plural_suffix(value);
    (stem.to_owned(), suffix)
}

#[pyfunction]
fn amass_amount_is_closed(
    value: &Bound<'_, PyAny>,
    allow_zero: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    if !allow_zero.is_exact_instance_of::<PyBool>() {
        return Ok(false);
    }
    is_positive(value, allow_zero.is_truthy()?)
}

#[pyfunction]
fn is_cast_amass_compiled_payload(effect: &Bound<'_, PyAny>) -> PyResult<bool> {
    if effect.cast::<PyMapping>().is_err()
        || fields(effect)?
            != ["op", "subtype", "amount", FIELD]
                .into_iter()
                .map(str::to_owned)
                .collect()
        || !field(effect, "op")?.eq("amass")?
        || !field(effect, "subtype")?.is_exact_instance_of::<PyString>()
    {
        return Ok(false);
    }
    let version = field(effect, FIELD)?;
    Ok(version.is_exact_instance_of::<PyInt>() && version.eq(1)?)
}

#[pyfunction]
fn closed_cast_amass_program(program: &Bound<'_, PyAny>, multi: bool) -> PyResult<bool> {
    Ok(!multi
        && program.getattr("event")?.eq("spell.cast")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("trigger_limit")?.is_none()
        && !program.getattr("requires_arbiter")?.is_truthy()?
        && program.getattr("effects")?.len()? == 1)
}

#[pyfunction]
fn cast_amass_receipt<'py>(
    decoded: &Bound<'py, PyAny>,
    item: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let invalid = || {
        PyValueError::new_err(
            "Cast-amount Amass requires its original committed noncreature cast and stack controller",
        )
    };
    let context = item.getattr("context")?;
    let original = item.getattr("controller")?;
    let resolving = field(&context, "currently_resolving")?;
    let copied_from = field(&context, "copied_from_stack")?;
    let from_copy = known_ref(&copied_from);
    let caster = decoded.getattr("controller")?;
    let stack = decoded.getattr("stack_ref")?;
    let incarnation = decoded.getattr("logical_object_id")?;
    if !item.getattr("kind")?.eq("triggered_ability")?
        || item.getattr("targets")?.is_truthy()?
        || !resolving.is_exact_instance_of::<PyBool>()
        || !resolving.is_truthy()?
        || !known_ref(&item.getattr("ref")?)
        || !known_ref(&original)
        || !field(&context, "event")?.eq("spell.cast")?
        || decoded.getattr("types")?.contains("creature")?
        || !caster.eq(field(&context, "controller")?)?
        || !stack.eq(field(&context, "stack")?)?
        || !incarnation.eq(field(&context, "logical_object_id")?)?
        || !decoded
            .getattr("object_id")?
            .eq(field(&context, "object_id")?)?
        || context.contains("copied_from_stack")? && !from_copy
        || !caster.eq(&original)? && !from_copy
    {
        return Err(invalid());
    }
    let mana = decoded.getattr("mana_value")?;
    if !(mana.is_exact_instance_of::<PyInt>() || mana.is_exact_instance_of::<PyFloat>())
        || !mana.eq(field(&context, "mana_value")?)?
    {
        return Err(invalid());
    }
    let value = mana.extract::<f64>()?;
    if !value.is_finite()
        || value < 0.0
        || value.fract() != 0.0
        || value >= ((i64::MAX as u64 + 1) as f64)
    {
        return Err(invalid());
    }
    let result = PyDict::new(item.py());
    result.set_item("schema_version", 1_i64)?;
    result.set_item("trigger", item.getattr("ref")?)?;
    result.set_item("actor", original)?;
    result.set_item("cast_stack", stack)?;
    result.set_item("cast_identity", incarnation)?;
    result.set_item("amount", value as i64)?;
    Ok(result)
}

#[pyfunction]
fn valid_amass_staged_fields(effect: &Bound<'_, PyAny>, staged: bool) -> PyResult<bool> {
    if effect.cast::<PyMapping>().is_err() {
        return Ok(false);
    }
    let mut expected = ["op", "subtype", "amount"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if staged {
        expected.insert(STAGE.into());
    }
    if effect.contains(RECEIPT)? {
        expected.insert(RECEIPT.into());
    }
    Ok(fields(effect)? == expected && field(effect, "op")?.eq("amass")?)
}

#[pyfunction]
fn valid_amass_stage_receipt(
    value: &Bound<'_, PyAny>,
    trigger: &str,
    actor: &str,
    amount: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    if value.cast::<PyMapping>().is_err()
        || fields(value)?
            != [
                "schema_version",
                "trigger",
                "actor",
                "cast_stack",
                "cast_identity",
                "amount",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect()
    {
        return Ok(false);
    }
    let version = field(value, "schema_version")?;
    let authored = field(value, "amount")?;
    Ok(version.is_exact_instance_of::<PyInt>()
        && version.eq(1)?
        && is_positive(&authored, true)?
        && is_positive(amount, true)?
        && authored.eq(amount)?
        && field(value, "trigger")?.eq(trigger)?
        && field(value, "actor")?.eq(actor)?
        && known_ref(&field(value, "cast_stack")?)
        && known_ref(&field(value, "cast_identity")?))
}

#[pyfunction]
fn strict_amass_refs(value: &Bound<'_, PyAny>, label: &str) -> PyResult<Vec<String>> {
    if !value.is_instance_of::<PyList>() && !value.is_instance_of::<PyTuple>() {
        return Err(PyValueError::new_err(format!("{label} must be a sequence")));
    }
    let invalid = || {
        PyValueError::new_err(format!(
            "{label} must contain unique nonempty object references"
        ))
    };
    let mut seen = BTreeSet::new();
    let mut refs = Vec::new();
    for row in value.try_iter()? {
        let reference = exact_text(&row?)
            .filter(|key| !key.is_empty())
            .ok_or_else(invalid)?;
        if !seen.insert(reference.clone()) {
            return Err(invalid());
        }
        refs.push(reference);
    }
    Ok(refs)
}

#[pyfunction]
fn amass_army_characteristics(row: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(row.getattr("types")?.contains("creature")? && row.getattr("subtypes")?.contains("army")?)
}

#[pyfunction]
fn amass_source_identity_valid(
    reference: &Bound<'_, PyAny>,
    object: &Bound<'_, PyAny>,
    logical: &Bound<'_, PyAny>,
    label: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let nonempty =
        |value: &Bound<'_, PyAny>| exact_text(value).is_some_and(|value| !value.is_empty());
    let invalid = || PyValueError::new_err("Amass source identity is malformed");
    if !reference.is_none() && !nonempty(reference) {
        return Err(invalid());
    }
    if object.is_none() != logical.is_none() {
        return Err(PyValueError::new_err("Amass source identity is incomplete"));
    }
    if !object.is_none() && (!nonempty(object) || !nonempty(logical)) {
        return Err(invalid());
    }
    if !nonempty(label) {
        return Err(PyValueError::new_err("Amass stack label is malformed"));
    }
    Ok(())
}

#[pyfunction]
fn is_controller_and_permanents_turn_hexproof(text: &str) -> bool {
    text.eq_ignore_ascii_case("You and permanents you control gain hexproof until end of turn.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_controller_and_permanents_turn_hexproof,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(parse_fixed_amass, module)?)?;
    module.add_function(wrap_pyfunction!(parse_cast_amass, module)?)?;
    module.add_function(wrap_pyfunction!(amass_subtype_surfaces, module)?)?;
    module.add_function(wrap_pyfunction!(plural_amass_surface, module)?)?;
    module.add_function(wrap_pyfunction!(amass_amount_is_closed, module)?)?;
    module.add_function(wrap_pyfunction!(is_cast_amass_compiled_payload, module)?)?;
    module.add_function(wrap_pyfunction!(closed_cast_amass_program, module)?)?;
    module.add_function(wrap_pyfunction!(cast_amass_receipt, module)?)?;
    module.add_function(wrap_pyfunction!(valid_amass_staged_fields, module)?)?;
    module.add_function(wrap_pyfunction!(valid_amass_stage_receipt, module)?)?;
    module.add_function(wrap_pyfunction!(strict_amass_refs, module)?)?;
    module.add_function(wrap_pyfunction!(amass_army_characteristics, module)?)?;
    module.add_function(wrap_pyfunction!(amass_source_identity_valid, module)?)?;
    Ok(())
}
