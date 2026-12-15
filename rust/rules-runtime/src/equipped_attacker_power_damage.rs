//! Preserve the equipped creature, its signed power, and its actual attack recipient.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PySet, PyString, PyTuple};

type Object<'py> = Bound<'py, PyAny>;
const FIELD: &str = "equipped_attack_power_damage";
const BODY: &str =
    "it deals damage equal to its power to the player or planeswalker it's attacking.";
const V3_FIELDS: &[&str] = &[
    "schema_version",
    "event",
    "source_snapshot",
    "event_id",
    "received_amount",
    "dealer_power",
    "attack_recipient",
];

fn integer(value: &Object<'_>, expected: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(expected)
}

fn exact_text(value: &Object<'_>) -> Option<String> {
    if !value.is_exact_instance_of::<PyString>() {
        return None;
    }
    value.extract::<String>().ok()
}

fn get<'py>(map: &Object<'py>, name: &str) -> PyResult<Object<'py>> {
    map.call_method1("get", (name,))
}

/// CR 301.5 and 608.2h. Count the original subject's reciprocal Equipment
/// attachments before it leaves, or read the current set while it remains.
#[pyfunction]
fn native_source_equipment_count(host: &Object<'_>, source: &Object<'_>) -> PyResult<usize> {
    let py = host.py();
    let cards = host.getattr("state")?.getattr("cards")?;
    let attached_identity = py
        .import("quorune.attachments")?
        .getattr("attached_object_identity")?;
    let identity_type = py
        .import("quorune.continuous_effect_model")?
        .getattr("ContinuousObjectIdentity")?;
    let identity = identity_type.call1((
        source.getattr("object_id")?,
        source.getattr("logical_object_id")?,
    ))?;
    let effective_data = host.getattr("_effective_card_data")?;
    let type_parts = host.getattr("_type_parts")?;
    let layer = py
        .import("quorune.continuous_effect_model")?
        .getattr("Layer")?
        .getattr("TYPE")?;
    let options = PyDict::new(py);
    options.set_item("maximum_layer", layer)?;
    let matches = PySet::empty(py)?;
    for object_id in source.getattr("attachments")?.try_iter()? {
        let object_id = object_id?;
        let equipment = cards.call_method1("get", (&object_id,))?;
        if equipment.is_none()
            || !attached_identity
                .call1((&cards, &equipment))?
                .eq(&identity)?
        {
            continue;
        }
        let facts = effective_data.call((&equipment,), Some(&options))?;
        let parts = type_parts.call1((facts.get_item("type_line")?,))?;
        if parts.get_item(0)?.contains("artifact")? && parts.get_item(1)?.contains("equipment")? {
            matches.add(object_id)?;
        }
    }
    Ok(matches.len())
}

#[pyfunction]
fn native_equipped_attacker_damage_text(body: &str) -> bool {
    let normalized = body
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('’', "'");
    normalized.eq_ignore_ascii_case(BODY)
}

#[pyfunction]
fn native_equipped_attacker_damage_effect<'py>(
    py: Python<'py>,
    attachment: &Object<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "damage")?;
    effect.set_item("source", "$context.card")?;
    effect.set_item("target", "$context.defender")?;
    effect.set_item("attacker", attachment)?;
    effect.set_item(FIELD, 1)?;
    Ok(effect)
}

#[pyfunction]
fn native_equipped_attacker_damage_closed(
    effect: &Object<'_>,
    attachment: &Object<'_>,
) -> PyResult<bool> {
    Ok(integer(&get(effect, FIELD)?, 1)
        && effect.eq(native_equipped_attacker_damage_effect(
            effect.py(),
            attachment,
        )?)?)
}

#[pyfunction]
fn native_attack_dealer_v3_fields(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
    PyTuple::new(py, V3_FIELDS.iter().copied())
}

#[pyfunction]
fn native_validate_attack_dealer_v3(
    event: &str,
    version: &Object<'_>,
    power: &Object<'_>,
) -> PyResult<()> {
    if event != "creature.attacks" || !integer(version, 3) || !power.is_exact_instance_of::<PyInt>()
    {
        return Err(PyValueError::new_err(
            "Version-three damage dealer requires a committed attack and signed power",
        ));
    }
    Ok(())
}

#[pyfunction]
fn native_equipped_attack_assignment<'py>(
    transition: &Object<'py>,
    context: &Object<'py>,
    attachment: &Object<'py>,
    attacker: &Object<'py>,
) -> PyResult<Object<'py>> {
    let invalid = || {
        PyValueError::new_err(
            "Equipped attack damage lost its committed attacker, attachment, or recipient",
        )
    };
    let attacker_id = attacker.getattr("object_id")?;
    let logical = attacker.getattr("logical_object_id")?;
    let reference = get(context, "card")?;
    let attached = attachment.getattr("attached_object")?;
    let relation = attachment.getattr("relation")?.getattr("value")?;
    if !transition
        .getattr("transition_id")?
        .eq(get(context, "event_id")?)?
        || !relation.eq("equipped_object")?
        || attached.is_none()
        || !attached.getattr("object_id")?.eq(&attacker_id)?
        || !attached.getattr("logical_object_id")?.eq(&logical)?
        || !attached.getattr("reference")?.eq(&reference)?
        || !attacker.getattr("ref")?.eq(&reference)?
    {
        return Err(invalid());
    }
    let controller = get(context, "controller")?;
    let mut authenticated = false;
    for participant in transition.getattr("participants")?.try_iter()? {
        let row = participant?;
        if row.getattr("object_id")?.eq(&attacker_id)?
            && row.getattr("logical_object_id")?.eq(&logical)?
            && row.getattr("reference")?.eq(&reference)?
            && row.getattr("controller")?.eq(&controller)?
        {
            authenticated = true;
            break;
        }
    }
    if !authenticated {
        return Err(invalid());
    }
    for assignment in transition.getattr("assignments")?.try_iter()? {
        let row = assignment?;
        if !row.getattr("attacker_object_id")?.eq(&attacker_id)? {
            continue;
        }
        let recipient = row.getattr("recipient")?;
        if !recipient
            .getattr("reference")?
            .eq(get(context, "defender")?)?
            || !recipient
                .getattr("defending_player")?
                .eq(get(context, "defending_player")?)?
        {
            return Err(invalid());
        }
        return Ok(recipient);
    }
    Err(invalid())
}

#[pyfunction]
fn native_live_equipped_attack_scope<'py>(
    live_ref: &Object<'py>,
    raw: &Object<'py>,
) -> PyResult<Option<(String, String, String, Option<String>)>> {
    let invalid =
        || PyValueError::new_err("Equipped attack damage found an unrepresented live recipient");
    if live_ref.is_none() {
        return Ok(None);
    }
    let reference = exact_text(live_ref).ok_or_else(invalid)?;
    let kind = exact_text(&get(raw, "kind")?).ok_or_else(invalid)?;
    let defender = exact_text(&get(raw, "defending_player")?).ok_or_else(invalid)?;
    let logical = get(raw, "logical_object_id")?;
    if !get(raw, "target")?.eq(&reference)? || reference.is_empty() || defender.is_empty() {
        return Err(invalid());
    }
    match kind.as_str() {
        "player" if reference == defender && logical.is_none() => {
            Ok(Some((kind, reference, defender, None)))
        }
        "planeswalker" | "battle" => {
            let logical = exact_text(&logical)
                .filter(|value| {
                    value
                        .rsplit_once('@')
                        .is_some_and(|(physical, _)| !physical.is_empty())
                })
                .ok_or_else(invalid)?;
            Ok(Some((kind, reference, defender, Some(logical))))
        }
        _ => Err(invalid()),
    }
}

#[pyfunction]
fn native_equipped_attack_damage_instruction<'py>(
    power: &Object<'py>,
    source: &Object<'py>,
    reference: &str,
    recipient: &Object<'py>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    if !power.is_exact_instance_of::<PyInt>() {
        return Err(PyValueError::new_err(
            "Equipped attack damage lost the original dealer power",
        ));
    }
    if power.le(0)? || recipient.is_none() {
        return Ok(None);
    }
    let effect = PyDict::new(power.py());
    effect.set_item("op", "damage")?;
    effect.set_item("source", reference)?;
    effect.set_item("source_snapshot", source)?;
    effect.set_item("target", recipient)?;
    effect.set_item("amount", power)?;
    Ok(Some(effect))
}

/// Preserve the distinction between a recipient total and each individual
/// source dealing damage, even when several sources hit the same player.
#[pyfunction]
fn native_controller_received_damage(text: &str) -> Option<(bool, &str)> {
    let (head, body) = text.split_once(", ")?;
    if body.is_empty() {
        return None;
    }
    let head = head.replace('’', "'").to_ascii_lowercase();
    match head.as_str() {
        "when you're dealt damage" | "whenever you're dealt damage" => Some((false, body)),
        "when you're dealt combat damage" | "whenever you're dealt combat damage" => {
            Some((true, body))
        }
        _ => None,
    }
}

#[pyfunction]
fn native_equipped_combat_player_or_battle_body(oracle: &str) -> Option<String> {
    const PREFIX: &str = "whenever equipped creature deals combat damage to a player or battle, ";
    let normalized = oracle.split_whitespace().collect::<Vec<_>>().join(" ");
    let prefix = normalized.get(..PREFIX.len())?;
    let body = normalized.get(PREFIX.len()..)?;
    (prefix.eq_ignore_ascii_case(PREFIX) && !body.is_empty()).then(|| body.to_owned())
}

#[pyfunction]
fn native_equipped_legendary_spirit_results_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "create two tapped 1/1 white Spirit creature tokens with flying. ",
        "If that creature is legendary, instead create two of those tokens that are tapped and attacking."
    ))
}

#[pyfunction]
fn native_equipped_block_pair_optional_draw_body(oracle: &str) -> Option<&'static str> {
    const BODY: &str = "you may draw two cards.";
    let material = oracle.split_whitespace().collect::<Vec<_>>().join(" ");
    material
        .eq_ignore_ascii_case(concat!(
            "Whenever equipped creature becomes blocked by a creature, ",
            "you may draw two cards."
        ))
        .then_some(BODY)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_source_equipment_count, module)?)?;
    module.add_function(wrap_pyfunction!(native_controller_received_damage, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_legendary_spirit_results_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_attacker_damage_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_attacker_damage_effect,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_attacker_damage_closed,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_attack_dealer_v3_fields, module)?)?;
    module.add_function(wrap_pyfunction!(native_validate_attack_dealer_v3, module)?)?;
    module.add_function(wrap_pyfunction!(native_equipped_attack_assignment, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_combat_player_or_battle_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_block_pair_optional_draw_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_live_equipped_attack_scope, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_equipped_attack_damage_instruction,
        module
    )?)?;
    Ok(())
}
