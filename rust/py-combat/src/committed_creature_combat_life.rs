//! Wire codec and scoped amount binding for a public combat damage dealer.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFrozenSet, PyInt, PyList, PySet, PyString, PyTuple};

type Object<'py> = Bound<'py, PyAny>;
const FIELD: &str = "combat_dealer_toughness_life";
const PATTERN: &str =
    r"you gain life equal to (?:that creature['’]s toughness|the toughness of that creature)[.]?";
const DEALT: &str = "damage.dealt";
const RECEIVED: &[&str] = &["damage.received", "combat.damage.received"];
const EVENTS: &[&str] = &[
    "creature.enter",
    "permanent.enter",
    "creature.attacks",
    "permanent.tap",
    "damage.received",
    "combat.damage.received",
    DEALT,
];
const BASE_FIELDS: &[&str] = &[
    "schema_version",
    "event",
    "source_snapshot",
    "event_id",
    "received_amount",
];

fn literal_int(value: &Object<'_>, literal: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(literal)
}

fn has_text(value: &Object<'_>) -> bool {
    value.is_exact_instance_of::<PyString>()
        && value.extract::<String>().is_ok_and(|name| !name.is_empty())
}

fn positive_int(value: &Object<'_>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyInt>() && value.gt(0)?)
}

#[pyfunction]
fn event_damage_source_events(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
    PyTuple::new(py, EVENTS.iter().copied())
}

#[pyfunction]
fn native_validate_event_damage_reference(
    event: &Object<'_>,
    version: &Object<'_>,
    kind: &Object<'_>,
) -> PyResult<()> {
    if !literal_int(version, 1)
        || !kind.eq("event_damage_source")?
        || !event.is_exact_instance_of::<PyString>()
        || !event
            .extract::<String>()
            .is_ok_and(|value| EVENTS.contains(&value.as_str()))
    {
        return Err(PyValueError::new_err(
            "Event damage source requires one proved public occurrence",
        ));
    }
    Ok(())
}

#[pyfunction]
fn native_event_damage_information_fields<'py>(
    py: Python<'py>,
    event: &Object<'py>,
    version: &Object<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let mut fields = BASE_FIELDS.to_vec();
    if event.eq(DEALT)? {
        fields.extend(["dealt_amount", "damaged_player"]);
        if literal_int(version, 2) {
            fields.push("dealer_toughness");
        }
    }
    PyTuple::new(py, fields)
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn native_validate_event_damage_information(
    event: &str,
    zone: &Object<'_>,
    physical: &Object<'_>,
    logical: &Object<'_>,
    version: &Object<'_>,
    event_id: &Object<'_>,
    received: &Object<'_>,
    dealt: &Object<'_>,
    player: &Object<'_>,
    toughness: &Object<'_>,
) -> PyResult<()> {
    let current_version = literal_int(version, 2);
    let same_incarnation = logical
        .extract::<String>()
        .ok()
        .zip(physical.extract::<String>().ok())
        .is_some_and(|(logical, physical)| {
            !physical.is_empty()
                && logical
                    .rsplit_once('@')
                    .is_some_and(|(prefix, _)| prefix == physical)
        });
    if !(current_version || literal_int(version, 1))
        || !zone.eq("battlefield")?
        || !same_incarnation
    {
        return Err(PyValueError::new_err(
            "Event damage source information requires its original battlefield incarnation",
        ));
    }
    if current_version {
        if event != DEALT || !toughness.is_exact_instance_of::<PyInt>() {
            return Err(PyValueError::new_err(
                "Version two dealer information requires its signed combat toughness",
            ));
        }
    } else if !toughness.is_none() {
        return Err(PyValueError::new_err(
            "Legacy damage dealer information cannot carry toughness",
        ));
    }
    if RECEIVED.contains(&event) {
        if !has_text(event_id) || !positive_int(received)? {
            return Err(PyValueError::new_err(
                "Received damage dealer requires its sealed positive committed amount and event",
            ));
        }
    } else if event == DEALT {
        if !has_text(event_id) || !received.is_none() || !positive_int(dealt)? || !has_text(player)
        {
            return Err(PyValueError::new_err(
                "Dealt damage dealer requires its sealed amount, player and transaction",
            ));
        }
    } else if !event_id.is_none() || !received.is_none() {
        return Err(PyValueError::new_err(
            "Other dealer events cannot borrow a received damage amount",
        ));
    }
    if event != DEALT && (!dealt.is_none() || !player.is_none()) {
        return Err(PyValueError::new_err(
            "Only the dealt event records its amount and player",
        ));
    }
    Ok(())
}

fn leaf<'py>(
    py: Python<'py>,
    field: &str,
    op: &str,
    value: impl IntoPyObject<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let term = PyDict::new(py);
    term.set_item("field", field)?;
    term.set_item("op", op)?;
    term.set_item("value", value)?;
    Ok(term)
}

#[pyfunction]
fn native_combat_dealer_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let terms = [
        leaf(py, "source_controller", "eq", "$source.controller")?,
        leaf(py, "source_zone", "eq", "battlefield")?,
        leaf(py, "target_kind", "eq", "player")?,
        leaf(py, "combat", "truthy", true)?,
        leaf(
            py,
            "source_types",
            "contains_any",
            PyList::new(py, ["creature"])?,
        )?,
    ];
    let condition = PyDict::new(py);
    condition.set_item("all", PyList::new(py, terms)?)?;
    Ok(condition)
}

#[pyfunction]
fn native_combat_dealer_matches_condition(
    condition: &Object<'_>,
    enriched: bool,
) -> PyResult<bool> {
    let py = condition.py();
    let expected = if enriched {
        native_combat_dealer_condition(py)?
    } else {
        let terms = [
            leaf(py, "source_controller", "eq", "$source.controller")?,
            leaf(py, "target_kind", "eq", "player")?,
            leaf(py, "combat", "truthy", true)?,
        ];
        let result = PyDict::new(py);
        result.set_item("all", PyList::new(py, terms)?)?;
        result
    };
    if !condition.eq(expected)? {
        return Ok(false);
    }
    let term = condition
        .get_item("all")?
        .get_item(if enriched { 3 } else { 2 })?;
    Ok(term.get_item("value")?.is_exact_instance_of::<PyBool>())
}

#[pyfunction]
fn native_combat_dealer_effect(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "life")?;
    effect.set_item("player", "$controller")?;
    effect.set_item(FIELD, 1)?;
    Ok(effect)
}

#[pyfunction]
fn native_combat_dealer_matches_effect(effect: &Object<'_>) -> PyResult<bool> {
    let Ok(fields) = effect.cast::<PyDict>() else {
        return Ok(false);
    };
    Ok(fields
        .get_item(FIELD)?
        .is_some_and(|value| literal_int(&value, 1))
        && effect.eq(native_combat_dealer_effect(effect.py())?)?)
}

#[pyfunction]
fn native_combat_dealer_text(
    regex: &Object<'_>,
    variant: &str,
    event: &str,
    active_zone: &str,
    body: &str,
) -> PyResult<bool> {
    if (variant, event, active_zone)
        != (
            "public_deals_combat_damage_to_a_player",
            DEALT,
            "battlefield",
        )
    {
        return Ok(false);
    }
    let body = body.split_whitespace().collect::<Vec<_>>().join(" ");
    Ok(!regex
        .call_method1("fullmatch", (PATTERN, body, regex.getattr("I")?))?
        .is_none())
}

fn text_is(dict: &Bound<'_, PyDict>, field: &str, expected: &str) -> PyResult<bool> {
    Ok(dict
        .get_item(field)?
        .and_then(|value| value.extract::<String>().ok())
        .as_deref()
        == Some(expected))
}

#[pyfunction]
fn native_is_combat_dealer_creature(types: &Object<'_>) -> PyResult<bool> {
    if let Ok(values) = types.cast::<PyList>() {
        values.contains("creature")
    } else if let Ok(values) = types.cast::<PyTuple>() {
        values.contains("creature")
    } else if let Ok(values) = types.cast::<PySet>() {
        values.contains("creature")
    } else if let Ok(values) = types.cast::<PyFrozenSet>() {
        values.contains("creature")
    } else {
        Ok(false)
    }
}

#[pyfunction]
fn native_combat_dealer_occurrence(
    context: &Bound<'_, PyDict>,
    controller: &str,
    kind: &str,
    version: &Object<'_>,
) -> PyResult<bool> {
    let combat = context.get_item("combat")?.is_some_and(|value| {
        value.is_exact_instance_of::<PyBool>() && value.extract::<bool>().ok() == Some(true)
    });
    let origin = match kind {
        "triggered_ability" => text_is(context, "source_controller", controller)?,
        "triggered_ability_copy" => context
            .get_item("copied_from_stack")?
            .as_ref()
            .is_some_and(has_text),
        _ => false,
    };
    let creature = match context.get_item("source_types")? {
        Some(types) => native_is_combat_dealer_creature(&types)?,
        None => false,
    };
    Ok(literal_int(version, 2)
        && combat
        && origin
        && creature
        && text_is(context, "target_kind", "player")?
        && text_is(context, "source_zone", "battlefield")?)
}

#[pyfunction]
fn native_combat_dealer_is_live(zone: &str, phased: bool, identity: &str, original: &str) -> bool {
    zone == "battlefield" && !phased && identity == original
}

#[pyfunction]
fn native_combat_dealer_life_instruction<'py>(
    controller: &str,
    toughness: &Object<'py>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    if !positive_int(toughness)? {
        return Ok(None);
    }
    let effect = PyDict::new(toughness.py());
    effect.set_item("op", "life")?;
    effect.set_item("player", controller)?;
    effect.set_item("delta", toughness)?;
    Ok(Some(effect))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(event_damage_source_events, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_event_damage_reference,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_event_damage_information_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_event_damage_information,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_combat_dealer_condition, module)?)?;
    module.add_function(wrap_pyfunction!(native_combat_dealer_effect, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_combat_dealer_matches_condition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_combat_dealer_matches_effect,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_combat_dealer_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_is_combat_dealer_creature, module)?)?;
    module.add_function(wrap_pyfunction!(native_combat_dealer_occurrence, module)?)?;
    module.add_function(wrap_pyfunction!(native_combat_dealer_is_live, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_combat_dealer_life_instruction,
        module
    )?)?;
    Ok(())
}
