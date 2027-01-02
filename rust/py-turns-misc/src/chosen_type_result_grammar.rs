use pyo3::prelude::*;
use pyo3::types::{PyModule, PyTuple};

use np_python_bridge::python_scalar_bridge::{Value, call, fields};

fn boost_amount(text: &str) -> Option<(u8, bool)> {
    let body = text
        .strip_prefix("creatures of the creature type of your choice get +")?
        .strip_suffix(" until end of turn")?;
    let (stats, trample) = body
        .strip_suffix(" and gain trample")
        .map_or((body, false), |stats| (stats, true));
    let (power, toughness) = stats.split_once("/+")?;
    if power != toughness
        || power.len() > 2
        || power.starts_with('0')
        || !power.bytes().all(|c| c.is_ascii_digit())
    {
        return None;
    }
    let amount = power.parse::<u8>().ok()?;
    (amount > 0).then_some((amount, trample))
}

#[pyfunction]
fn native_chosen_creature_type_result(
    normalized: &str,
) -> Option<(&'static str, Option<u8>, bool)> {
    let scope = match normalized {
        "choose a creature type. draw a card for each permanent you control of that type." => {
            "controlled_permanent_draw"
        }
        "choose a creature type. target player draws x cards and loses x life, where x is the number of creatures they control of the chosen type." => {
            "target_player_creature_draw_and_loss"
        }
        "choose a creature type. create a treasure token for each creature you control of that type." => {
            "controlled_creature_treasure"
        }
        "choose a creature type. reveal cards from the top of your library until you reveal x creature cards of the chosen type, where x is the number of creatures you control of that type. put those cards onto the battlefield, then shuffle the rest of the revealed cards into your library." => {
            "controlled_count_reveal_entry"
        }
        "choose a creature type. reveal cards from the top of your library until you reveal a creature card of that type. put that card onto the battlefield and shuffle the rest into your library." => {
            "reveal_until_entry"
        }
        "choose a creature type. creatures that aren't of the chosen type get -3/-3 until end of turn." => {
            "nonmatching_creature_stats"
        }
        "choose a creature type. return all creatures that aren't of the chosen type to their owners' hands." => {
            "nonmatching_creature_return"
        }
        "choose a creature type. return all creature cards of the chosen type from your graveyard to the battlefield." => {
            "own_graveyard_creature_return"
        }
        "choose a creature type. creatures you control of the chosen type get +1/+0 and gain indestructible until end of turn." => {
            "controlled_creature_power_indestructible"
        }
        "choose a creature type. other permanents you control of that type gain hexproof and indestructible until end of turn." => {
            "other_controlled_permanent_protection"
        }
        _ => {
            let material = normalized.strip_suffix('.').unwrap_or(normalized);
            let (amount, trample) = boost_amount(material)?;
            return Some(("boost", Some(amount), trample));
        }
    };
    Some((scope, None, false))
}

#[pyfunction]
fn native_target_player_chosen_type_results<'py>(
    query: &Value<'py>,
    predicate: &Value<'py>,
    player: &str,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = query.py();
    let zones = PyTuple::new(py, ["battlefield"])?;
    let options = fields!(py, "zones" => zones, "controller" => player);
    let rows = query.call_method("objects", (), Some(&options))?;
    let count = call(
        py,
        "quorune.object_query",
        "query_objects",
        (rows, predicate),
        None,
    )?
    .len()?;
    if count == 0 {
        return Ok(PyTuple::empty(py));
    }
    let draw = fields!(py, "op" => "draw", "player" => player, "count" => count, "private" => true);
    let loss = fields!(py, "op" => "lose_life", "player" => player, "amount" => count);
    PyTuple::new(py, [draw, loss])
}

#[pyfunction]
fn native_chosen_type_original_recipient(
    source_object: &str,
    source_logical: &str,
    current_object: &str,
    current_logical: &str,
) -> bool {
    !source_object.is_empty()
        && !source_logical.is_empty()
        && source_object == current_object
        && source_logical == current_logical
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_chosen_creature_type_result,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_target_player_chosen_type_results,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_chosen_type_original_recipient,
        module
    )?)?;
    Ok(())
}
