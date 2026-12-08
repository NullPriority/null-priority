//! Source-attributed damage followed by a predicate on the original land entrant.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString, PyTuple};

type Object<'py> = Bound<'py, PyAny>;
const AMOUNT: &str = "landfall_subtype_mana";
const LAND_SUBTYPES: &[&str] = &["plains", "island", "swamp", "mountain", "forest"];
const MANA: &[&str] = &["W", "U", "B", "R", "G", "C"];
const TEXT: &str = r"(?P<source>.+?) deals (?P<count>[1-5]) damage to each opponent[.] If that land is an? (?P<subtype>Plains|Island|Swamp|Mountain|Forest), add \{(?P<mana>[WUBRGC])\}[.]";
const PLAINS: &str = "you may return target nonland permanent card from your graveyard to your hand. if that land is a plains, you may return that nonland permanent card to the battlefield instead.";

fn positive_integer(value: &Object<'_>, literal: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(literal)
}

fn exact_text(value: &Object<'_>) -> Option<String> {
    if !value.is_exact_instance_of::<PyString>() {
        return None;
    }
    value.extract::<String>().ok()
}

fn normalize(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

#[pyfunction]
fn native_plains_return_text(body: &str) -> bool {
    normalize(body).eq_ignore_ascii_case(PLAINS)
}

fn mana_effect<'py>(
    py: Python<'py>,
    color: &str,
    subtype: Option<&str>,
) -> PyResult<Bound<'py, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "mana")?;
    effect.set_item("player", "$controller")?;
    effect.set_item("color", color)?;
    if let Some(subtype) = subtype {
        let fields = PyDict::new(py);
        fields.set_item("schema_version", 1)?;
        fields.set_item("subtype", subtype)?;
        let marked = PyDict::new(py);
        marked.set_item(AMOUNT, fields)?;
        effect.set_item("amount", marked)?;
    } else {
        effect.set_item("amount", 1)?;
    }
    effect.set_item("source", "$source")?;
    Ok(effect)
}

fn damage_effect(py: Python<'_>, count: i64) -> PyResult<Bound<'_, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "damage_each_opponent")?;
    effect.set_item("source", "$source")?;
    effect.set_item("amount", count)?;
    Ok(effect)
}

#[pyfunction]
fn native_land_entry_damage_mana_text<'py>(
    py: Python<'py>,
    body: &str,
    regex: &Object<'py>,
    source_subject: &Object<'py>,
    card_name: &Object<'py>,
) -> PyResult<Option<(Bound<'py, PyDict>, Bound<'py, PyDict>)>> {
    let capture = regex.call_method1("fullmatch", (TEXT, normalize(body), regex.getattr("I")?))?;
    if capture.is_none() {
        return Ok(None);
    }
    let kwargs = PyDict::new(py);
    kwargs.set_item("card_name", card_name)?;
    if !source_subject
        .call((capture.get_item("source")?,), Some(&kwargs))?
        .is_truthy()?
    {
        return Ok(None);
    }
    let count = capture
        .get_item("count")?
        .extract::<String>()?
        .parse::<i64>()
        .map_err(|_| PyValueError::new_err("Land entry damage requires a bounded fixed amount"))?;
    let color = capture
        .get_item("mana")?
        .extract::<String>()?
        .to_ascii_uppercase();
    let subtype = capture
        .get_item("subtype")?
        .extract::<String>()?
        .to_ascii_lowercase();
    Ok(Some((
        damage_effect(py, count)?,
        mana_effect(py, &color, Some(&subtype))?,
    )))
}

fn additional_mana(effect: &Object<'_>) -> PyResult<Option<(String, String)>> {
    let Ok(effect_fields) = effect.cast::<PyDict>() else {
        return Ok(None);
    };
    let raw_amount = effect_fields.get_item("amount")?;
    let Some(raw_amount) = raw_amount
        .as_ref()
        .and_then(|item| item.cast::<PyDict>().ok())
    else {
        return Ok(None);
    };
    let raw_marked = raw_amount.get_item(AMOUNT)?;
    let Some(raw_marked) = raw_marked
        .as_ref()
        .and_then(|item| item.cast::<PyDict>().ok())
    else {
        return Ok(None);
    };
    let Some(color) = effect_fields
        .get_item("color")?
        .as_ref()
        .and_then(exact_text)
    else {
        return Ok(None);
    };
    let Some(subtype) = raw_marked
        .get_item("subtype")?
        .as_ref()
        .and_then(exact_text)
    else {
        return Ok(None);
    };
    if !MANA.contains(&color.as_str())
        || !LAND_SUBTYPES.contains(&subtype.as_str())
        || !raw_marked
            .get_item("schema_version")?
            .is_some_and(|version| positive_integer(&version, 1))
        || !effect.eq(mana_effect(effect.py(), &color, Some(&subtype))?)?
    {
        return Ok(None);
    }
    Ok(Some((color, subtype)))
}

#[pyfunction]
fn native_land_entry_damage_mana_scope(effects: &Object<'_>) -> PyResult<Option<String>> {
    let Ok(effects) = effects.cast::<PyList>() else {
        return Ok(None);
    };
    if effects.len() != 2 {
        return Ok(None);
    }
    let damage = effects.get_item(0)?;
    let Ok(fields) = damage.cast::<PyDict>() else {
        return Ok(None);
    };
    let amount = fields.get_item("amount")?;
    let Some(count) = amount
        .as_ref()
        .filter(|value| value.is_exact_instance_of::<PyInt>())
        .and_then(|value| value.extract::<i64>().ok())
        .filter(|amount| (1..=5).contains(amount))
    else {
        return Ok(None);
    };
    if !damage.eq(damage_effect(damage.py(), count)?)? {
        return Ok(None);
    }
    Ok(additional_mana(&effects.get_item(1)?)?.map(|(_, subtype)| subtype))
}

#[pyfunction]
fn native_bound_land_entry_mana<'py>(
    effect: &Object<'py>,
    current_matches: bool,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let (color, _) = additional_mana(effect)?.ok_or_else(|| {
        PyValueError::new_err("Land entry mana lost its exact subtype and fixed symbol")
    })?;
    if !current_matches {
        return Ok(None);
    }
    Ok(Some(mana_effect(effect.py(), &color, None)?))
}

#[pyfunction]
fn native_entry_observation_identity(
    event: &str,
    expected: &str,
    context: &Object<'_>,
) -> PyResult<String> {
    let invalid =
        || PyValueError::new_err("An entrant observation requires a committed permanent entry");
    let get = |key| context.call_method1("get", (key,));
    let identity = exact_text(&get("card_object_identity")?).ok_or_else(invalid)?;
    let change = get("card_zone_change_counter")?;
    let types = get("types")?;
    if event != expected
        || !get("to")?.eq("battlefield")?
        || !change.is_exact_instance_of::<PyInt>()
        || change.lt(0)?
        || !(types.is_instance_of::<PyList>() || types.is_instance_of::<PyTuple>())
    {
        return Err(invalid());
    }
    let (physical, count) = identity.rsplit_once('@').ok_or_else(invalid)?;
    let stored = change.call_method0("__str__")?.extract::<String>()?;
    if physical.is_empty() || count != stored {
        return Err(PyValueError::new_err(
            "Entrant observation has inconsistent incarnation",
        ));
    }
    Ok(physical.to_owned())
}

#[pyfunction]
fn native_entry_observation_identifies(
    card: &Object<'_>,
    reference: &str,
    physical: &str,
    logical: &str,
) -> PyResult<bool> {
    Ok(!card.is_none()
        && card.getattr("zone")?.eq("battlefield")?
        && !card.getattr("phased_out")?.is_truthy()?
        && card.getattr("ref")?.eq(reference)?
        && card.getattr("object_id")?.eq(physical)?
        && card.getattr("logical_object_id")?.eq(logical)?)
}

#[pyfunction]
fn native_entry_has_land_subtype(
    types: &Object<'_>,
    subtypes: &Object<'_>,
    subtype: &str,
) -> PyResult<bool> {
    Ok(
        LAND_SUBTYPES.contains(&subtype)
            && types.contains("land")?
            && subtypes.contains(subtype)?,
    )
}

#[pyfunction]
fn native_entry_land_mana_observation<'py>(
    value: &Object<'py>,
) -> PyResult<(Object<'py>, String, Option<bool>)> {
    let invalid = || PyValueError::new_err("Land entry mana lost its original subtype observation");
    let get = |key| value.call_method1("get", (key,));
    let Some(subtype) = exact_text(&get("subtype")?) else {
        return Err(invalid());
    };
    let matches = get("last_known_matches")?;
    let version = get("schema_version")?;
    if value.len()? != 4
        || !value.contains("last_known_matches")?
        || !LAND_SUBTYPES.contains(&subtype.as_str())
        || !positive_integer(&version, 1)
        || !(matches.is_none() || matches.is_exact_instance_of::<PyBool>())
    {
        return Err(invalid());
    }
    Ok((get("entrant")?, subtype, matches.extract()?))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_plains_return_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_land_entry_damage_mana_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_land_entry_damage_mana_scope,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_bound_land_entry_mana, module)?)?;
    module.add_function(wrap_pyfunction!(native_entry_observation_identity, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_observation_identifies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_entry_has_land_subtype, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_land_mana_observation,
        module
    )?)?;
    Ok(())
}
