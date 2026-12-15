//! Typed recurring draw scopes on one spell cast or one committed entry.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString, PyTuple};

type Object<'py> = Bound<'py, PyAny>;
const FIELD: &str = "turn_creature_cast_draw";
const TYPES: &str = "entry_types";
const CAST: &str = "spell.cast";
const ENTRY: &str = "permanent.enter";
const CAST_LABEL: &str = "Draw a card when you cast a creature spell this turn";
const ENTRY_LABEL: &str =
    "Draw a card when a creature or enchantment enters under your control this turn";
const ENTRY_TYPES: &[&str] = &["creature", "enchantment"];

fn value_field<'py>(mapping: &Object<'py>, key: &str) -> PyResult<Object<'py>> {
    mapping.call_method1("get", (key,))
}

fn exact_int(value: &Object<'_>, expected: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(expected)
}

fn exact_text(value: &Object<'_>) -> Option<String> {
    value
        .is_exact_instance_of::<PyString>()
        .then(|| value.extract::<String>().ok())
        .flatten()
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum DrawScope {
    Cast,
    Entry,
}

impl DrawScope {
    fn code(self) -> i64 {
        match self {
            Self::Cast => 1,
            Self::Entry => 2,
        }
    }
    fn event(self) -> &'static str {
        match self {
            Self::Cast => CAST,
            Self::Entry => ENTRY,
        }
    }
    fn label(self) -> &'static str {
        match self {
            Self::Cast => CAST_LABEL,
            Self::Entry => ENTRY_LABEL,
        }
    }
    fn read(code: i64) -> PyResult<Self> {
        match code {
            1 => Ok(Self::Cast),
            2 => Ok(Self::Entry),
            _ => Err(PyValueError::new_err(
                "Same-turn draw has an unsupported scope",
            )),
        }
    }
    fn marker(self, py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        let wire = PyDict::new(py);
        wire.set_item(FIELD, self.code())?;
        if self == Self::Entry {
            wire.set_item(TYPES, PyList::new(py, ENTRY_TYPES.iter().copied())?)?;
        }
        Ok(wire)
    }
}

fn scope_of(mapping: &Object<'_>) -> PyResult<DrawScope> {
    let invalid = || {
        PyValueError::new_err(
            "Same-turn creature-cast draw requires one closed resolving instruction",
        )
    };
    let version = value_field(mapping, FIELD)?;
    if exact_int(&version, 1) {
        return Ok(DrawScope::Cast);
    }
    if exact_int(&version, 2) {
        let types = value_field(mapping, TYPES)?;
        if (types.is_instance_of::<PyList>() || types.is_instance_of::<PyTuple>())
            && types.extract::<Vec<String>>().is_ok_and(|values| {
                values
                    .iter()
                    .map(String::as_str)
                    .eq(ENTRY_TYPES.iter().copied())
            })
        {
            return Ok(DrawScope::Entry);
        }
    }
    Err(invalid())
}

#[pyfunction]
fn native_same_turn_draw_text(text: &str) -> Option<i64> {
    let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
    if normalized.eq_ignore_ascii_case("Whenever you cast a creature spell this turn, draw a card.")
    {
        Some(1)
    } else if normalized.eq_ignore_ascii_case(
        "Whenever a creature or enchantment you control enters this turn, draw a card.",
    ) {
        Some(2)
    } else {
        None
    }
}

#[pyfunction]
fn native_same_turn_draw_effect(py: Python<'_>, version: i64) -> PyResult<Bound<'_, PyDict>> {
    let scope = DrawScope::read(version)?;
    let effect = PyDict::new(py);
    effect.set_item("op", "delayed_trigger")?;
    effect.set_item("controller", "$controller")?;
    effect.call_method1("update", (scope.marker(py)?,))?;
    Ok(effect)
}

#[pyfunction]
fn native_same_turn_draw_mode(effect: &Object<'_>, actor: &str) -> PyResult<i64> {
    let scope = scope_of(effect)?;
    let valid = effect.len()?
        == 3 + usize::from(scope == DrawScope::Entry) + usize::from(actor != "$controller")
        && value_field(effect, "op")?.eq("delayed_trigger")?
        && value_field(effect, "controller")?.eq(actor)?
        && (actor == "$controller" || effect.contains("_runtime_source")?);
    if !valid {
        return Err(PyValueError::new_err(
            "Same-turn creature-cast draw requires one closed resolving instruction",
        ));
    }
    Ok(scope.code())
}

#[pyfunction]
fn native_same_turn_draw_schedule(
    py: Python<'_>,
    version: i64,
) -> PyResult<(&'static str, &'static str, Bound<'_, PyDict>)> {
    let scope = DrawScope::read(version)?;
    Ok((scope.event(), scope.label(), scope.marker(py)?))
}

#[pyfunction]
fn native_same_turn_draw_trigger_scope(trigger: &Object<'_>) -> PyResult<i64> {
    let condition = trigger.getattr("condition")?;
    let scope = scope_of(&condition)?;
    let created = trigger.getattr("created_turn_sequence")?;
    let expiry = trigger.getattr("expires_turn_sequence")?;
    let once = trigger.getattr("once")?;
    let controller = trigger.getattr("controller")?;
    if condition.len()? != 1 + usize::from(scope == DrawScope::Entry)
        || !trigger.getattr("event_kind")?.eq(scope.event())?
        || !trigger.getattr("label")?.eq(scope.label())?
        || exact_text(&controller).is_none_or(|seat| seat.is_empty())
        || !once.is_exact_instance_of::<PyBool>()
        || once.is_truthy()?
        || !trigger.getattr("active")?.is_exact_instance_of::<PyBool>()
        || !created.is_exact_instance_of::<PyInt>()
        || created.lt(0)?
        || !expiry.is_exact_instance_of::<PyInt>()
        || !expiry.eq(created)?
        || !trigger
            .getattr("stack_template")?
            .eq(PyDict::new(trigger.py()))?
        || !trigger.getattr("source_object_id")?.is_none()
        || !trigger.getattr("source_logical_object_id")?.is_none()
        || trigger.getattr("referred_object_ids")?.is_truthy()?
    {
        return Err(PyValueError::new_err(
            "Same-turn creature-cast draw requires its exact repeated subscription",
        ));
    }
    Ok(scope.code())
}

#[pyfunction]
fn native_same_turn_entry_draw_matches(context: &Object<'_>, controller: &str) -> PyResult<bool> {
    if !value_field(context, "controller")?.eq(controller)?
        || !value_field(context, "to")?.eq("battlefield")?
        || value_field(context, "from")?.eq("battlefield")?
        || exact_text(&value_field(context, "card")?).is_none_or(|ref_| ref_.is_empty())
    {
        return Ok(false);
    }
    let Some(identity) = exact_text(&value_field(context, "card_object_identity")?) else {
        return Ok(false);
    };
    let Some((physical, counter)) = identity.rsplit_once('@') else {
        return Ok(false);
    };
    let version = value_field(context, "card_zone_change_counter")?;
    let types = value_field(context, "types")?;
    if physical.is_empty()
        || !version.is_exact_instance_of::<PyInt>()
        || version.lt(0)?
        || version.call_method0("__str__")?.extract::<String>()? != counter
        || !(types.is_instance_of::<PyList>() || types.is_instance_of::<PyTuple>())
    {
        return Ok(false);
    }
    Ok(types.contains("creature")? || types.contains("enchantment")?)
}

#[pyfunction]
fn native_same_turn_life_gain_loss_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "Whenever you gain life this turn, each opponent loses that much life.",
    )
}

#[pyfunction]
fn native_life_gain_loss_matches(context: &Object<'_>, controller: &str) -> PyResult<bool> {
    let amount = value_field(context, "amount")?;
    Ok(value_field(context, "player")?.eq(controller)?
        && amount.is_exact_instance_of::<PyInt>()
        && amount.gt(0)?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_same_turn_life_gain_loss_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_life_gain_loss_matches, module)?)?;
    module.add_function(wrap_pyfunction!(native_same_turn_draw_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_same_turn_draw_effect, module)?)?;
    module.add_function(wrap_pyfunction!(native_same_turn_draw_mode, module)?)?;
    module.add_function(wrap_pyfunction!(native_same_turn_draw_schedule, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_same_turn_draw_trigger_scope,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_same_turn_entry_draw_matches,
        module
    )?)?;
    Ok(())
}
