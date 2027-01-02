//! Portable validation of closed choice and continuation records.

use std::collections::BTreeSet;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyBytes, PyInt, PyModule, PyString};

use crate::c8_turn_results::native_library_edge_choice;
use np_python_bridge::python_scalar_bridge::{Value, exact_fields, exact_int, get, map, sequence};

const DISCARD_COPY: &str = "paid_discarded_creature_zombie_copy";
const DISCARD_COPY_FIELDS: &[&str] = &["op", "schema_version", "player", "discarded", "cost"];
const LIBRARY_CHOICE: &str = "mixed_target_owner_library_position";
const LIBRARY_MOVE: &str = "mixed_owner_library_position_version";
const LIBRARY_FIELDS: &[&str] = &[
    "op",
    "schema_version",
    "player",
    "target",
    "card",
    "object_id",
    "logical_object_id",
    "zone",
    "stack_ref",
    "controller",
];
const ATTACK_PAIR: &str = "attacker_controller_draw_lose_life";
const ATTACK_PAIR_FIELDS: &[&str] = &["op", "schema_version", "player", "attacker", "recipients"];

fn wire(value: &Value<'_>, operation: &str, fields: &[&str]) -> PyResult<bool> {
    Ok(map(value)?
        && exact_fields(value, fields)?
        && get(value, "op")?.eq(operation)?
        && exact_int(&get(value, "schema_version")?, 1)?)
}

fn text(value: &Value<'_>) -> PyResult<Option<String>> {
    if !value.is_exact_instance_of::<PyString>() {
        return Ok(None);
    }
    let value: String = value.extract()?;
    Ok((!value.is_empty()).then_some(value))
}

#[pyfunction]
fn native_discard_copy_choice(effect: &Value<'_>, actor: &str, controller: &str) -> PyResult<bool> {
    if actor != controller
        || !wire(effect, DISCARD_COPY, DISCARD_COPY_FIELDS)?
        || !get(effect, "player")?.eq(actor)?
    {
        return Ok(false);
    }
    let cost = get(effect, "cost")?;
    Ok(map(&cost)?
        && exact_fields(&cost, &["GENERIC", "U"])?
        && exact_int(&get(&cost, "GENERIC")?, 2)?
        && exact_int(&get(&cost, "U")?, 1)?)
}

#[pyfunction]
fn native_discard_copy_answer(
    effect: &Value<'_>,
    response: &Value<'_>,
    controller: &str,
    active: Vec<String>,
) -> PyResult<Option<bool>> {
    if !active.iter().any(|seat| seat == controller)
        || !native_discard_copy_choice(effect, controller, controller)?
        || !map(response)?
    {
        return Ok(None);
    }
    let pay = get(response, "pay")?;
    if !pay.is_exact_instance_of::<PyBool>() {
        return Ok(None);
    }
    Ok(Some(pay.extract()?))
}

#[pyfunction]
fn native_discard_copy_commit(effect: &Value<'_>, controller: &str) -> PyResult<bool> {
    if !wire(
        effect,
        "commit_discarded_creature_zombie_copy",
        &["op", "schema_version", "player", "discarded"],
    )? || !get(effect, "player")?.eq(controller)?
    {
        return Ok(false);
    }
    let identity = get(effect, "discarded")?;
    if identity.is_none() {
        return Ok(true);
    }
    let fields = &["object_id", "logical_object_id", "ref", "zone"];
    if !map(&identity)? || !exact_fields(&identity, fields)? {
        return Ok(false);
    }
    for field in fields {
        if text(&get(&identity, field)?)?.is_none() {
            return Ok(false);
        }
    }
    Ok(true)
}

fn public_library_target(effect: &Value<'_>) -> PyResult<Option<String>> {
    for field in [
        "player",
        "target",
        "card",
        "object_id",
        "logical_object_id",
        "controller",
    ] {
        if text(&get(effect, field)?)?.is_none() {
            return Ok(None);
        }
    }
    let zone = get(effect, "zone")?;
    let stack_ref = get(effect, "stack_ref")?;
    if zone.eq("stack")? {
        return if get(effect, "target")?.eq(&stack_ref)? {
            text(&stack_ref)
        } else {
            Ok(None)
        };
    }
    if stack_ref.is_none() && (zone.eq("battlefield")? || zone.eq("graveyard")?) {
        let card = get(effect, "card")?;
        return if get(effect, "target")?.eq(&card)? {
            text(&card)
        } else {
            Ok(None)
        };
    }
    Ok(None)
}

#[pyfunction]
fn native_library_choice_target(
    effect: &Value<'_>,
    owner: &str,
    controller: &str,
) -> PyResult<Option<String>> {
    if !wire(effect, LIBRARY_CHOICE, LIBRARY_FIELDS)?
        || !get(effect, "player")?.eq(owner)?
        || !get(effect, "controller")?.eq(controller)?
    {
        return Ok(None);
    }
    public_library_target(effect)
}

fn library_edge(value: &Value<'_>) -> PyResult<Option<String>> {
    Ok(text(value)?.filter(|edge| native_library_edge_choice(edge)))
}

#[pyfunction]
fn native_library_choice_answer(
    effect: &Value<'_>,
    response: &Value<'_>,
    controller: &str,
) -> PyResult<Option<(String, String)>> {
    if !wire(effect, LIBRARY_CHOICE, LIBRARY_FIELDS)?
        || !get(effect, "controller")?.eq(controller)?
        || !map(response)?
    {
        return Ok(None);
    }
    for key in response.try_iter()? {
        let key = key?;
        let Some(key) = text(&key)? else {
            return Ok(None);
        };
        if !matches!(key.as_str(), "action" | "choice" | "choice_schema") {
            return Ok(None);
        }
    }
    if response.contains("action")? && !get(response, "action")?.eq("choose")? {
        return Ok(None);
    }
    Ok(public_library_target(effect)?.zip(library_edge(&get(response, "choice")?)?))
}

#[pyfunction]
fn native_library_move_choice(effect: &Value<'_>, operation: &str) -> PyResult<bool> {
    if operation != "move"
        || !map(effect)?
        || !get(effect, "op")?.eq("move")?
        || !exact_int(&get(effect, "schema_version")?, 1)?
        || !exact_int(&get(effect, LIBRARY_MOVE)?, 1)?
        || library_edge(&get(effect, "position")?)?.is_none()
    {
        return Ok(false);
    }
    for field in LIBRARY_FIELDS {
        if !effect.contains(*field)? {
            return Ok(false);
        }
    }
    for key in effect.try_iter()? {
        let key = key?;
        let Some(key) = text(&key)? else {
            return Ok(false);
        };
        if !LIBRARY_FIELDS.contains(&key.as_str())
            && !matches!(
                key.as_str(),
                LIBRARY_MOVE
                    | "position"
                    | "_runtime_source"
                    | "_replacement_selections"
                    | "reason"
            )
        {
            return Ok(false);
        }
    }
    Ok(public_library_target(effect)?.is_some())
}

#[pyfunction]
fn native_attack_pair_choice(
    effect: &Value<'_>,
    actor: &str,
    controller: &str,
    active: Vec<String>,
) -> PyResult<Option<(bool, Vec<String>)>> {
    if !map(effect)? || actor != controller || !get(effect, "player")?.eq(actor)? {
        return Ok(None);
    }
    let mut fields = ATTACK_PAIR_FIELDS.to_vec();
    if effect.contains("stage")? {
        fields.push("stage");
    }
    if !wire(effect, ATTACK_PAIR, &fields)? {
        return Ok(None);
    }
    let draw = if effect.contains("stage")? {
        let stage = get(effect, "stage")?;
        if stage.eq("draw")? {
            true
        } else if stage.eq("loss")? {
            false
        } else {
            return Ok(None);
        }
    } else {
        true
    };
    let Some(attacker) = text(&get(effect, "attacker")?)? else {
        return Ok(None);
    };
    let rows = get(effect, "recipients")?;
    if !sequence(&rows) {
        return Ok(None);
    }
    let mut seen = BTreeSet::new();
    let mut current = Vec::new();
    for recipient in rows.try_iter()? {
        let Some(seat) = text(&recipient?)? else {
            return Ok(None);
        };
        if (seat != actor && seat != attacker) || !seen.insert(seat.clone()) {
            return Ok(None);
        }
        if active.contains(&seat) {
            current.push(seat);
        }
    }
    Ok(Some((draw, current)))
}

#[pyfunction]
fn native_targeted_damage_choices(
    effect: &Value<'_>,
    actor: &str,
    controller: &str,
) -> PyResult<Option<(String, String)>> {
    let fields = &[
        "op",
        "schema_version",
        "player",
        "target",
        "source",
        "source_snapshot",
        "recipient",
    ];
    if actor != controller
        || !wire(
            effect,
            "damage_target_player_or_planeswalker_discard_sacrifice",
            fields,
        )?
        || !get(effect, "player")?.eq(actor)?
    {
        return Ok(None);
    }
    let target = text(&get(effect, "target")?)?;
    let recipient = text(&get(effect, "recipient")?)?;
    Ok(target.zip(recipient))
}

type OrderedTargetRoles = (Option<String>, Option<String>, Option<String>);

#[pyfunction]
fn native_ordered_result_roles(
    effect: &Value<'_>,
    actor: &str,
    controller: &str,
) -> PyResult<Option<OrderedTargetRoles>> {
    let fields = &[
        "op",
        "schema_version",
        "player",
        "source",
        "source_snapshot",
        "roles",
    ];
    if actor != controller
        || !wire(effect, "mixed_target_life_discard_damage_counters", fields)?
        || !get(effect, "player")?.eq(actor)?
    {
        return Ok(None);
    }
    let roles = get(effect, "roles")?;
    if !sequence(&roles) || roles.len()? != 3 {
        return Ok(None);
    }
    let mut decoded = [None, None, None];
    for (role, value) in decoded.iter_mut().zip(roles.try_iter()?) {
        let value = value?;
        if !value.is_none() {
            *role = text(&value)?;
            if role.is_none() {
                return Ok(None);
            }
        }
    }
    let [player, damage, counters] = decoded;
    Ok(Some((player, damage, counters)))
}

#[pyfunction]
#[pyo3(signature = (groups, prefix, limit=3))]
fn native_bind_selected_graveyard_shuffle(
    groups: &Value<'_>,
    prefix: &str,
    limit: usize,
) -> PyResult<Option<(String, Vec<String>)>> {
    if !map(groups)? {
        return Err(PyValueError::new_err(
            "The original target groups are unavailable",
        ));
    }
    let players = get(groups, &format!("{prefix}player"))?;
    let cards = get(groups, &format!("{prefix}cards"))?;
    if !(2..=4).contains(&limit)
        || !sequence(&players)
        || players.len()? != 1
        || !sequence(&cards)
        || cards.len()? > limit
    {
        return Err(PyValueError::new_err(
            "Target player or card cardinality changed",
        ));
    }
    let player = players.get_item(0)?;
    if player.is_none() {
        return Ok(None);
    }
    let player =
        text(&player)?.ok_or_else(|| PyValueError::new_err("The target player is malformed"))?;
    let mut selected = Vec::new();
    for card in cards.try_iter()? {
        let card = card?;
        if !card.is_none() {
            let reference =
                text(&card)?.ok_or_else(|| PyValueError::new_err("A target card is malformed"))?;
            if selected.contains(&reference) {
                return Err(PyValueError::new_err(
                    "The target cards must remain distinct",
                ));
            }
            selected.push(reference);
        }
    }
    Ok(Some((player, selected)))
}

#[pyfunction]
fn native_selected_graveyard_shuffle(
    effect: &Value<'_>,
    actor: &str,
    controller: &str,
) -> PyResult<Option<(String, Vec<String>)>> {
    let op = "shuffle_target_player_selected_graveyard";
    let limit = if wire(
        effect,
        op,
        &["op", "schema_version", "actor", "player", "cards"],
    )? {
        3
    } else if wire(
        effect,
        op,
        &[
            "op",
            "schema_version",
            "actor",
            "player",
            "cards",
            "card_limit",
        ],
    )? {
        let value = get(effect, "card_limit")?;
        if exact_int(&value, 2)? {
            2
        } else if exact_int(&value, 4)? {
            4
        } else {
            return Ok(None);
        }
    } else {
        return Ok(None);
    };
    if !get(effect, "actor")?.eq(controller)? {
        return Ok(None);
    }
    let Some(player) = text(&get(effect, "player")?)? else {
        return Ok(None);
    };
    let cards = get(effect, "cards")?;
    if (actor != controller && actor != player) || !sequence(&cards) || cards.len()? > limit {
        return Ok(None);
    }
    let mut decoded = Vec::new();
    for value in cards.try_iter()? {
        let Some(reference) = text(&value?)? else {
            return Ok(None);
        };
        if decoded.contains(&reference) {
            return Ok(None);
        }
        decoded.push(reference);
    }
    Ok(Some((player, decoded)))
}

const LOOT_DISCARD: &str = "loot_committed_spell_discard_life";
const LOOT_BASE: &[&str] = &["op", "schema_version", "player"];
const LOOT_COMMIT: &[&str] = &[
    "op",
    "schema_version",
    "player",
    "stage",
    "ref",
    "identity",
    "_stack_ref",
];

#[pyfunction]
fn native_loot_discard_stage(
    effect: &Value<'_>,
    actor: &str,
    controller: &str,
    stack_ref: &str,
) -> PyResult<Option<bool>> {
    if actor != controller || !map(effect)? || !get(effect, "player")?.eq(actor)? {
        return Ok(None);
    }
    if wire(effect, LOOT_DISCARD, LOOT_BASE)? {
        return Ok(Some(false));
    }
    if wire(effect, LOOT_DISCARD, LOOT_COMMIT)?
        && get(effect, "stage")?.eq("commit")?
        && get(effect, "_stack_ref")?.eq(stack_ref)?
        && text(&get(effect, "ref")?)?.is_some()
        && text(&get(effect, "identity")?)?.is_some()
    {
        return Ok(Some(true));
    }
    Ok(None)
}

#[pyfunction]
fn native_loot_discard_answer(
    effect: &Value<'_>,
    response: &Value<'_>,
    stack_ref: &str,
) -> PyResult<Option<(String, String)>> {
    let fields = &["op", "schema_version", "player", "_hand", "_stack_ref"];
    if !wire(effect, LOOT_DISCARD, fields)?
        || !get(effect, "_stack_ref")?.eq(stack_ref)?
        || !map(response)?
    {
        return Ok(None);
    }
    for field in response.try_iter()? {
        let field: String = field?.extract()?;
        if !matches!(
            field.as_str(),
            "action" | "action_id" | "choice_schema" | "cards"
        ) {
            return Ok(None);
        }
    }
    let cards = get(response, "cards")?;
    if !sequence(&cards) || cards.len()? != 1 {
        return Ok(None);
    }
    let Some(reference) = text(&cards.get_item(0)?)? else {
        return Ok(None);
    };
    let hand = get(effect, "_hand")?;
    if !map(&hand)? {
        return Ok(None);
    }
    Ok(text(&get(&hand, &reference)?)?.map(|identity| (reference, identity)))
}

#[pyfunction]
fn native_counted_reveal_state(
    effect: &Value<'_>,
    actor: &str,
) -> PyResult<Option<(String, Vec<String>)>> {
    const STATE: &str = "cast_x_reveal_state_v1";
    const ORDER: &str = "cast_x_reveal_graveyard_order_v1";
    let mut fields = vec!["op", "schema_version", "player", "stop_count"];
    if !map(effect)? {
        return Ok(None);
    }
    for field in [STATE, ORDER] {
        if effect.contains(field)? {
            fields.push(field);
        }
    }
    if !wire(effect, "cast_x_creature_reveal_partition", &fields)?
        || !get(effect, "player")?.eq(actor)?
    {
        return Ok(None);
    }
    let count = get(effect, "stop_count")?;
    if !count.is_exact_instance_of::<PyInt>() || count.extract::<usize>().is_err() {
        return Ok(None);
    }
    let state = get(effect, STATE)?;
    if state.is_none() {
        return Ok(Some(("start".to_owned(), Vec::new())));
    }
    decode_counted_reveal_partition(&state)
}

fn decode_counted_reveal_partition(state: &Value<'_>) -> PyResult<Option<(String, Vec<String>)>> {
    if !map(state)? || !exact_fields(state, &["phase", "looked", "selected"])? {
        return Ok(None);
    }
    let Some(phase) = text(&get(state, "phase")?)? else {
        return Ok(None);
    };
    if !matches!(phase.as_str(), "graveyard" | "bottom") {
        return Ok(None);
    }
    let looked = get(state, "looked")?;
    let selected = get(state, "selected")?;
    if !sequence(&looked) || looked.len()? == 0 || !sequence(&selected) {
        return Ok(None);
    }
    let mut remaining = BTreeSet::new();
    for row in looked.try_iter()? {
        let row = row?;
        if !map(&row)? {
            return Ok(None);
        }
        let Some(reference) = text(&get(&row, "ref")?)? else {
            return Ok(None);
        };
        if !remaining.insert(reference) {
            return Ok(None);
        }
    }
    let mut decoded = Vec::new();
    for reference in selected.try_iter()? {
        let Some(reference) = text(&reference?)? else {
            return Ok(None);
        };
        if !remaining.remove(&reference) {
            return Ok(None);
        }
        decoded.push(reference);
    }
    Ok(Some((phase, decoded)))
}

#[pyfunction]
fn native_repeatable_blink_pair_is_closed(
    effects: &Value<'_>,
    group: &Value<'_>,
    expected_group: &Value<'_>,
    expected_spec: &Value<'_>,
) -> PyResult<bool> {
    if !sequence(effects) || effects.len()? != 2 || !group.eq(expected_group)? {
        return Ok(false);
    }
    let exile = effects.get_item(0)?;
    let returning = effects.get_item(1)?;
    if !map(&exile)?
        || !map(&returning)?
        || !exact_fields(&exile, &["op", "phase", "binding_id", "spec", "cards"])?
        || !exact_fields(&returning, &["op", "phase", "binding_id", "spec"])?
        || !get(&exile, "op")?.eq("linked_exile_return")?
        || !get(&returning, "op")?.eq("linked_exile_return")?
        || !get(&exile, "phase")?.eq("exile")?
        || !get(&returning, "phase")?.eq("return")?
        || !get(&exile, "cards")?.eq("$targets")?
        || !get(&exile, "spec")?.eq(expected_spec)?
        || !get(&returning, "spec")?.eq(expected_spec)?
        || !exact_int(&get(&get(&exile, "spec")?, "schema_version")?, 1)?
        || !exact_int(&get(&get(&returning, "spec")?, "schema_version")?, 1)?
        || !get(&get(&exile, "spec")?, "tapped")?.is(&PyBool::new(exile.py(), true))
        || !get(&get(&returning, "spec")?, "tapped")?.is(&PyBool::new(returning.py(), true))
    {
        return Ok(false);
    }
    let Some(binding) = text(&get(&exile, "binding_id")?)? else {
        return Ok(false);
    };
    Ok(binding.starts_with("blink:") && get(&returning, "binding_id")?.eq(binding)?)
}

#[pyfunction]
fn native_repeatable_blink_binding(py: Python<'_>, alias: &str, binding: &str) -> PyResult<String> {
    let contents = format!("{alias}:{binding}");
    let digest: String = py
        .import("hashlib")?
        .call_method1("sha256", (PyBytes::new(py, contents.as_bytes()),))?
        .call_method0("hexdigest")?
        .extract()?;
    Ok(format!("blink:{}", &digest[..24]))
}

#[pyfunction]
fn native_repeatable_blink_current_targets(
    host: &Value<'_>,
    snapshots: &Value<'_>,
    targets: Vec<Option<String>>,
    matches_identity: &Value<'_>,
) -> PyResult<Vec<String>> {
    let mut current = Vec::new();
    for reference in targets.into_iter().flatten() {
        let snapshot = get(snapshots, &reference)?;
        if !map(&snapshot)?
            || get(&snapshot, "object_id")?.is_none()
            || get(&snapshot, "zone_change_counter")?.is_none()
        {
            return Err(PyValueError::new_err(
                "Repeatable blink lost its announced target identity",
            ));
        }
        if matches_identity
            .call1((host, &reference, snapshot))?
            .extract::<bool>()?
        {
            current.push(reference);
        }
    }
    Ok(current)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_discard_copy_choice, module)?)?;
    module.add_function(wrap_pyfunction!(native_discard_copy_answer, module)?)?;
    module.add_function(wrap_pyfunction!(native_discard_copy_commit, module)?)?;
    module.add_function(wrap_pyfunction!(native_library_choice_target, module)?)?;
    module.add_function(wrap_pyfunction!(native_library_choice_answer, module)?)?;
    module.add_function(wrap_pyfunction!(native_library_move_choice, module)?)?;
    module.add_function(wrap_pyfunction!(native_attack_pair_choice, module)?)?;
    module.add_function(wrap_pyfunction!(native_targeted_damage_choices, module)?)?;
    module.add_function(wrap_pyfunction!(native_ordered_result_roles, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_bind_selected_graveyard_shuffle,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_selected_graveyard_shuffle, module)?)?;
    module.add_function(wrap_pyfunction!(native_loot_discard_stage, module)?)?;
    module.add_function(wrap_pyfunction!(native_loot_discard_answer, module)?)?;
    module.add_function(wrap_pyfunction!(native_counted_reveal_state, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_repeatable_blink_pair_is_closed,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_repeatable_blink_binding, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_repeatable_blink_current_targets,
        module
    )?)?;
    Ok(())
}
