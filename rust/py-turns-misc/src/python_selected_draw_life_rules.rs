use crate::selected_draw_life_rules as rules;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyMapping, PyString, PyTuple};
use std::collections::BTreeSet;

const VERSION_KEY: &str = "event_optional_draw_version";
const CONTROLLER: &str = "reward_controller";
const AMOUNT: &str = "life_reward";
const PHASE: &str = "selected_draw_life_phase";

fn field<'py>(mapping: &Bound<'py, PyAny>, key: &str) -> PyResult<Bound<'py, PyAny>> {
    mapping.call_method1("get", (key,))
}

fn text(value: &Bound<'_, PyAny>) -> Option<String> {
    value
        .is_exact_instance_of::<PyString>()
        .then(|| value.extract::<String>().ok())
        .flatten()
}

fn stable(value: &str) -> bool {
    !value.is_empty() && !value.starts_with('$')
}

fn exact_number(value: &Bound<'_, PyAny>) -> Option<i64> {
    value
        .is_exact_instance_of::<PyInt>()
        .then(|| value.extract::<i64>().ok())
        .flatten()
}

fn keys(value: &Bound<'_, PyAny>) -> PyResult<BTreeSet<String>> {
    Ok(value
        .cast::<PyMapping>()?
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect())
}

#[pyfunction]
fn parse_selected_draw_life_amount(text: &str) -> Option<i64> {
    rules::selected_draw_life_amount(text)
}

#[pyfunction]
fn make_selected_draw_life_offer(py: Python<'_>, amount: i64) -> PyResult<Bound<'_, PyDict>> {
    let effect = PyDict::new(py);
    effect.set_item("op", "offer_draw")?;
    effect.set_item(VERSION_KEY, rules::OFFER_VERSION)?;
    effect.set_item(CONTROLLER, "$controller")?;
    effect.set_item("count", 1_i64)?;
    effect.set_item("private", true)?;
    effect.set_item(AMOUNT, amount)?;
    Ok(effect)
}

#[pyfunction]
fn validate_selected_draw_life_offer(
    effect: &Bound<'_, PyAny>,
    materialized: bool,
) -> PyResult<i64> {
    let invalid = || {
        PyValueError::new_err(
            "The table draw offer requires its closed fixed private draw and life reward",
        )
    };
    let actual = keys(effect)?;
    let expected: BTreeSet<_> = ["op", VERSION_KEY, CONTROLLER, "count", "private", AMOUNT]
        .into_iter()
        .map(str::to_owned)
        .collect();
    let stages = ["player", "table_draw_order", "table_draw_choices"];
    if !(actual == expected
        || materialized
            && actual.len() == expected.len() + stages.len()
            && expected.is_subset(&actual)
            && stages.iter().all(|key| actual.contains(*key)))
    {
        return Err(invalid());
    }
    let controller = text(&field(effect, CONTROLLER)?).ok_or_else(invalid)?;
    if (if materialized {
        !stable(&controller) || controller.trim() != controller
    } else {
        controller != "$controller"
    }) || !field(effect, "op")?.eq("offer_draw")?
        || exact_number(&field(effect, VERSION_KEY)?) != Some(rules::OFFER_VERSION)
        || exact_number(&field(effect, "count")?) != Some(1)
    {
        return Err(invalid());
    }
    let private = field(effect, "private")?;
    if !private.is_exact_instance_of::<PyBool>() || !private.is_truthy()? {
        return Err(invalid());
    }
    exact_number(&field(effect, AMOUNT)?)
        .filter(|amount| *amount > 0)
        .ok_or_else(invalid)
}

fn list_or_tuple(value: &Bound<'_, PyAny>) -> bool {
    value.is_instance_of::<PyList>() || value.is_instance_of::<PyTuple>()
}

fn names(value: &Bound<'_, PyAny>) -> PyResult<Option<Vec<String>>> {
    if !list_or_tuple(value) {
        return Ok(None);
    }
    let rows = value
        .try_iter()?
        .map(|row| row.map(|row| text(&row)))
        .collect::<PyResult<Option<Vec<_>>>>()?;
    Ok(rows)
}

#[pyfunction]
fn validate_selected_draw_order(
    given: &Bound<'_, PyAny>,
    choices: &Bound<'_, PyAny>,
    expected: Vec<String>,
    current: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    Ok(names(given)? == Some(expected.clone())
        && names(choices)?.is_some_and(|choices| {
            choices.len() < expected.len()
                && choices.iter().all(|answer| rules::known_answer(answer))
                && text(current).as_ref() == expected.get(choices.len())
        }))
}

#[pyfunction]
fn accepted_selected_drawers(order: Vec<String>, choices: Vec<String>) -> Vec<String> {
    rules::accepted_players(&order, &choices)
}

#[pyfunction]
fn valid_distinct_draw_observer(
    stack: &Bound<'_, PyAny>,
    controller: &Bound<'_, PyAny>,
    selected: &Bound<'_, PyAny>,
) -> bool {
    [stack, controller]
        .into_iter()
        .all(|value| text(value).is_some_and(|value| stable(&value)))
        && selected.is_exact_instance_of::<PyBool>()
}

#[pyfunction]
fn distinct_draw_observer_variant(
    value: &Bound<'_, PyAny>,
    action: &str,
) -> PyResult<Option<bool>> {
    if value.cast::<PyMapping>().is_err() || !field(value, "action")?.eq(action)? {
        return Ok(None);
    }
    let actual = keys(value)?;
    let mut expected = ["action", "stack_ref", "controller"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if actual == expected {
        return Ok(Some(false));
    }
    expected.insert("schema_version".into());
    Ok(
        (actual == expected && exact_number(&field(value, "schema_version")?) == Some(2))
            .then_some(true),
    )
}

#[pyfunction]
fn valid_distinct_draw_receipt_seats(
    opponents: &Bound<'_, PyTuple>,
    drawers: &Bound<'_, PyTuple>,
    controller: &str,
    selected: bool,
) -> PyResult<bool> {
    let Some(opponents) = names(opponents.as_any())? else {
        return Ok(false);
    };
    let Some(drawers) = names(drawers.as_any())? else {
        return Ok(false);
    };
    Ok(rules::valid_receipt_seats(
        &opponents, &drawers, controller, selected,
    ))
}

#[pyfunction]
fn distinct_draw_receipt_add(
    opponents: Vec<String>,
    drawers: Vec<String>,
    player: &str,
) -> Option<Vec<String>> {
    rules::observed_draw(&opponents, &drawers, player)
}

#[pyfunction]
fn optional_group_draw_order(
    version: i64,
    effect: &Bound<'_, PyAny>,
    seats: Vec<String>,
    active: Vec<String>,
    apnap: Vec<String>,
) -> PyResult<Vec<String>> {
    let caster = field(effect, "cast_participant")?;
    let protected = field(effect, "protected_player")?;
    let reward = field(effect, CONTROLLER)?;
    if version == 8 || version == 4 {
        let caster = text(&caster).unwrap_or_default();
        let Some(index) = seats.iter().position(|seat| *seat == caster) else {
            let error = if version == 8 {
                "The opponent offer requires a known spell controller"
            } else {
                "Optional cast opponent draws require a known original caster"
            };
            return Err(PyValueError::new_err(error));
        };
        if version == 8 {
            return Ok(seats[index + 1..]
                .iter()
                .chain(seats[..index].iter())
                .cloned()
                .collect());
        }
        return Ok(apnap.into_iter().filter(|seat| *seat != caster).collect());
    }
    let controller = if effect.contains(CONTROLLER)? {
        text(&reward)
    } else {
        text(&protected)
    }
    .unwrap_or_default();
    if !seats.contains(&controller) {
        return Err(PyValueError::new_err(
            "Optional table draws require their original known controller",
        ));
    }
    if effect.contains("protected_player")?
        && (text(&protected).as_ref() != Some(&controller) || !active.contains(&controller))
    {
        return Err(PyValueError::new_err(
            "Optional table draws require their current protected controller",
        ));
    }
    Ok(apnap)
}

#[pyfunction]
fn selected_draw_program_is_activation(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    if !program.getattr("event")?.eq("activate")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || program.getattr("effects")?.len()? != 1
    {
        return Ok(false);
    }
    let handlers = program.getattr("handlers")?;
    if handlers.len()? != 1 {
        return Ok(false);
    }
    let activation = handlers.get_item(0)?;
    Ok(
        field(&activation, "handler_id")?.eq("activation.catalog.pinned.v1")?
            && exact_number(&field(&activation, "schema_version")?) == Some(1)
            && field(&activation, "event")?.eq("activate")?,
    )
}

#[pyfunction]
fn distinct_draw_matches_resolving_item(
    item: &Bound<'_, PyAny>,
    observer: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let kind = if observer.getattr("selected")?.is_truthy()? {
        "activated_ability"
    } else {
        "spell"
    };
    let resolving = field(&item.getattr("context")?, "currently_resolving")?;
    Ok(item.getattr("ref")?.eq(observer.getattr("stack_ref")?)?
        && item
            .getattr("controller")?
            .eq(observer.getattr("controller")?)?
        && item.getattr("kind")?.eq(kind)?
        && resolving.is_exact_instance_of::<PyBool>()
        && resolving.is_truthy()?)
}

#[pyfunction]
fn selected_draw_item_is_resolving_activation(item: &Bound<'_, PyAny>) -> PyResult<bool> {
    let resolving = field(&item.getattr("context")?, "currently_resolving")?;
    Ok(item.getattr("kind")?.eq("activated_ability")?
        && !item.getattr("targets")?.is_truthy()?
        && resolving.is_exact_instance_of::<PyBool>()
        && resolving.is_truthy()?)
}

#[pyfunction]
fn selected_draw_offer_binding<'py>(
    effect: &Bound<'py, PyAny>,
    controller: &str,
    amount: i64,
) -> PyResult<Bound<'py, PyDict>> {
    let player = field(effect, CONTROLLER)?;
    let unbound = player.eq("$controller")?;
    let actual = validate_selected_draw_life_offer(effect, !unbound)?;
    if actual != amount || !unbound && !player.eq(controller)? {
        let error = if unbound {
            "The activating draw offer changed its reward"
        } else {
            "The activating draw continuation changed its controller or reward"
        };
        return Err(PyValueError::new_err(error));
    }
    let copied = PyDict::new(effect.py());
    for key in effect.cast::<PyMapping>()?.keys()?.try_iter()? {
        let key = key?;
        copied.set_item(&key, effect.get_item(&key)?)?;
    }
    if unbound {
        copied.set_item(CONTROLLER, controller)?;
    }
    Ok(copied)
}

#[pyfunction]
fn selected_draw_life_phase(effect: &Bound<'_, PyAny>, amount: i64) -> PyResult<&'static str> {
    let route = field(effect, PHASE)?;
    let op = field(effect, "op")?;
    let actual = keys(effect)?;
    if route.eq("draw")?
        && op.eq("draw_each_player")?
        && actual
            == ["op", PHASE, "players"]
                .into_iter()
                .map(str::to_owned)
                .collect()
    {
        return Ok("draw");
    }
    if route.eq("life")?
        && op.eq("life")?
        && actual
            == ["op", PHASE, "delta"]
                .into_iter()
                .map(str::to_owned)
                .collect()
        && exact_number(&field(effect, "delta")?) == Some(amount)
    {
        return Ok("life");
    }
    Err(PyValueError::new_err(
        "The selected draw result changed its registered life reward",
    ))
}

#[pyfunction]
fn actual_drawers_in_apnap(order: Vec<String>, receipts: BTreeSet<String>) -> Vec<String> {
    order
        .into_iter()
        .filter(|seat| receipts.contains(seat))
        .collect()
}

#[pyfunction]
fn validate_draw_batch_observer(
    effect: &Bound<'_, PyAny>,
    actor: &str,
    observation: &Bound<'_, PyAny>,
    source: &Bound<'_, PyAny>,
    selected: bool,
    one_card: bool,
) -> PyResult<()> {
    if selected
        && (effect.contains("scope")?
            || !effect.contains("players")?
            || source.is_none()
            || !source
                .getattr("stack_ref")?
                .eq(observation.getattr("stack_ref")?)?)
    {
        return Err(PyValueError::new_err(
            "The observer requires its original selected draw and resolving item",
        ));
    }
    let private = field(effect, "private")?;
    if (!selected && !field(effect, "scope")?.eq("controller_opponents")?)
        || !observation.getattr("controller")?.eq(actor)?
        || !one_card
        || !private.is_exact_instance_of::<PyBool>()
        || !private.is_truthy()?
    {
        return Err(PyValueError::new_err(
            "The observer requires its original private opponent draw",
        ));
    }
    Ok(())
}

#[pyfunction]
fn validate_selected_player_draw_fields(
    effect: &Bound<'_, PyAny>,
    observer: Option<&str>,
) -> PyResult<()> {
    if effect.contains("controller_count")? {
        return Err(PyValueError::new_err(
            "A controller draw count requires the shared recipient scope",
        ));
    }
    if effect.contains("players")? {
        for key in keys(effect)? {
            if !matches!(
                key.as_str(),
                "op" | "players" | "count" | "private" | "reason"
            ) && Some(key.as_str()) != observer
            {
                return Err(PyValueError::new_err(
                    "Selected draw recipients conflict with another scope",
                ));
            }
        }
    }
    Ok(())
}

fn exact_private_draw(effect: &Bound<'_, PyAny>, version: i64, fixed: bool) -> PyResult<bool> {
    let count = field(effect, "count")?;
    let private = field(effect, "private")?;
    Ok(field(effect, "op")?.eq("offer_draw")?
        && exact_number(&field(effect, VERSION_KEY)?) == Some(version)
        && count.is_exact_instance_of::<PyInt>()
        && (if fixed { count.eq(1)? } else { count.ge(1)? })
        && private.is_exact_instance_of::<PyBool>()
        && private.is_truthy()?)
}

fn strict_seat(value: &Bound<'_, PyAny>) -> bool {
    text(value).is_some_and(|text| stable(&text) && text.trim() == text)
}

#[pyfunction]
fn validate_group_optional_draw_payload<'py>(
    effect: &Bound<'py, PyAny>,
    version: i64,
    materialized: bool,
) -> PyResult<Bound<'py, PyAny>> {
    let (controller_field, original, extra, order_field, choices_field, bad_player, bad_shape) =
        match version {
            4 => (
                "cast_participant",
                "$context.player",
                None,
                "cast_draw_order",
                "cast_draw_choices",
                "Optional cast opponent draws require their materialized caster",
                "Optional cast opponent draws require the closed one-card offer",
            ),
            6 => (
                "protected_player",
                "$controller",
                None,
                "table_draw_order",
                "table_draw_choices",
                "Optional table draws require their materialized trigger controller",
                "Optional table draws require the closed one-card offer and protected player",
            ),
            8 => (
                "cast_participant",
                "$controller",
                Some("token"),
                "cast_draw_order",
                "cast_draw_choices",
                "The opponent offer requires the original spell controller",
                "The opponent offer requires a closed draw and matching token",
            ),
            _ => {
                return Err(PyValueError::new_err(
                    "Unsupported group optional draw payload",
                ));
            }
        };
    let controller = field(effect, controller_field)?;
    if materialized && !strict_seat(&controller) {
        return Err(PyValueError::new_err(bad_player));
    }
    if !materialized && version == 8 && !controller.eq(original)? {
        return Err(PyValueError::new_err(
            "The opponent offer requires its original controller reference",
        ));
    }
    let mut expected = ["op", VERSION_KEY, controller_field, "count", "private"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    expected.extend(extra.into_iter().map(str::to_owned));
    let actual = keys(effect)?;
    let stage = ["player", order_field, choices_field];
    if materialized && stage.iter().all(|key| actual.contains(*key)) {
        expected.extend(stage.into_iter().map(str::to_owned));
    }
    if actual != expected
        || !exact_private_draw(effect, version, true)?
        || !materialized && !controller.eq(original)?
    {
        return Err(PyValueError::new_err(bad_shape));
    }
    if let Some(key) = extra {
        let token = effect.get_item(key)?;
        if token.cast::<PyMapping>().is_err() || !field(&token, "controller")?.eq(controller)? {
            return Err(PyValueError::new_err(bad_shape));
        }
        return Ok(token);
    }
    Ok(controller)
}

#[pyfunction]
fn ordinary_tempting_creature_token(token: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(token.get_item("quantity")?.eq(1)?
        && !token.contains("tapped")?
        && field(&token.get_item("characteristics")?, "type_line")?
            .str()?
            .to_str()?
            .starts_with("Token Creature — "))
}

#[pyfunction]
fn optional_draw_seat_payload<'py>(
    effect: &Bound<'py, PyAny>,
    version: i64,
    materialized: bool,
) -> PyResult<Bound<'py, PyAny>> {
    let invalid = || {
        PyValueError::new_err(match version {
            3 | 9 => "Damage dealer draw requires one complete private draw for its chooser",
            5 => "Defending-player draw requires its exact private draw and combat result",
            _ => "Event optional draw requires the complete version-one private fixed draw",
        })
    };
    if version == 5
        && materialized
        && (!strict_seat(&field(effect, "player")?) || !strict_seat(&field(effect, "drawer")?))
    {
        return Err(PyValueError::new_err(
            "Defending-player draw requires its materialized chooser and drawer",
        ));
    }
    let expected = ["op", "player", "drawer", "count", "private", VERSION_KEY]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if effect.cast::<PyMapping>().is_err()
        || keys(effect)? != expected
        || !exact_private_draw(effect, version, version != 1)?
    {
        return Err(invalid());
    }
    let player = effect.get_item("player")?;
    let drawer = effect.get_item("drawer")?;
    match version {
        5 => {
            if !materialized
                && (!player.eq("$context.defending_player")? || !drawer.eq("$controller")?)
            {
                return Err(invalid());
            }
        }
        3 | 9 => {
            if !player.eq(drawer)? {
                return Err(invalid());
            }
            if materialized && !text(&player).is_some_and(|text| stable(&text)) {
                return Err(PyValueError::new_err(
                    "Damage dealer draw requires a materialized current or last-known controller",
                ));
            }
        }
        _ => {
            if !player.eq(drawer)? {
                return Err(PyValueError::new_err(
                    "The sealed event participant must both choose and draw",
                ));
            }
            if materialized && !text(&player).is_some_and(|text| stable(&text)) {
                return Err(PyValueError::new_err(
                    "The event draw participant must already be materialized",
                ));
            }
            if !materialized && !player.eq("$context.defending_player")? {
                return Err(PyValueError::new_err(
                    "Only the represented defending-player reference is admitted",
                ));
            }
        }
    }
    Ok(player)
}

#[pyfunction]
fn optional_draw_program_scope(
    program: &Bound<'_, PyAny>,
    event: &str,
    zone: &str,
    count: usize,
    reject_grouped: bool,
    no_targets: bool,
) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq(event)?
        && program.getattr("active_zone")?.eq(zone)?
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && (!no_targets || program.getattr("target_schema")?.is_none())
        && (!reject_grouped
            || !program
                .getattr("coverage")?
                .contains("one_or_more_event_batch")?)
        && program.getattr("effects")?.len()? == count)
}

#[pyfunction]
fn native_optional_life_gain_counter_set_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever you gain life, you may put that many +1/+1 counters on each creature you control. ",
        "Do this only once each turn."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_optional_life_gain_counter_set_text,
        module
    )?)?;
    module.add("SELECTED_DRAW_LIFE_OFFER_VERSION", rules::OFFER_VERSION)?;
    module.add_function(wrap_pyfunction!(parse_selected_draw_life_amount, module)?)?;
    module.add_function(wrap_pyfunction!(make_selected_draw_life_offer, module)?)?;
    module.add_function(wrap_pyfunction!(validate_selected_draw_life_offer, module)?)?;
    module.add_function(wrap_pyfunction!(validate_selected_draw_order, module)?)?;
    module.add_function(wrap_pyfunction!(accepted_selected_drawers, module)?)?;
    module.add_function(wrap_pyfunction!(valid_distinct_draw_observer, module)?)?;
    module.add_function(wrap_pyfunction!(distinct_draw_observer_variant, module)?)?;
    module.add_function(wrap_pyfunction!(valid_distinct_draw_receipt_seats, module)?)?;
    module.add_function(wrap_pyfunction!(distinct_draw_receipt_add, module)?)?;
    module.add_function(wrap_pyfunction!(optional_group_draw_order, module)?)?;
    module.add_function(wrap_pyfunction!(
        selected_draw_program_is_activation,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        distinct_draw_matches_resolving_item,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        selected_draw_item_is_resolving_activation,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(selected_draw_offer_binding, module)?)?;
    module.add_function(wrap_pyfunction!(selected_draw_life_phase, module)?)?;
    module.add_function(wrap_pyfunction!(actual_drawers_in_apnap, module)?)?;
    module.add_function(wrap_pyfunction!(validate_draw_batch_observer, module)?)?;
    module.add_function(wrap_pyfunction!(
        validate_selected_player_draw_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        validate_group_optional_draw_payload,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(ordinary_tempting_creature_token, module)?)?;
    module.add_function(wrap_pyfunction!(optional_draw_seat_payload, module)?)?;
    module.add_function(wrap_pyfunction!(optional_draw_program_scope, module)?)?;
    Ok(())
}
