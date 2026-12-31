use crate::event_player_draw_templates::{self as grammar, Route};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyMapping};
use std::collections::BTreeSet;

#[pyfunction]
pub fn event_optional_draw_route(
    event: &str,
    zone: &str,
    variant: &str,
    normalized: &str,
    trimmed: &str,
    counter_combat_variant: &str,
    damage_dealer_variant: &str,
) -> Option<(&'static str, String)> {
    let scope = grammar::Scope {
        event,
        zone,
        variant,
        counter_combat_variant,
        damage_dealer_variant,
    };
    let value = match grammar::route(scope, normalized, trimmed)? {
        Route::CounterDrawProliferate => ("counter-proliferate", ""),
        Route::TableDrawAttackRestriction => ("table-attack-restriction", ""),
        Route::CastOpposingPlayersDraw => ("cast-opponent-draw", ""),
        Route::CastRecruit => ("cast-recruit", ""),
        Route::DamageDealerDraw => ("damage-dealer-draw", ""),
        Route::DamageDealerLifeDraw => ("damage-dealer-life-draw", ""),
        Route::DefenderDrawCombatRemoval => ("defender-combat-removal", ""),
        Route::DefenderOptionalDraw(amount) => ("defender-optional-draw", amount),
    };
    Some((value.0, value.1.to_owned()))
}

#[pyfunction]
pub fn tempting_draw_token_definition(text: &str) -> Option<String> {
    grammar::tempting_token(text).map(str::to_owned)
}

#[pyfunction]
fn tempting_announced_token_definition(text: &str) -> Option<String> {
    grammar::tempting_announced_token(text).map(str::to_owned)
}

#[pyfunction]
pub fn validate_defender_optional_draw_leaf(effect: &Bound<'_, PyMapping>) -> PyResult<bool> {
    let keys: BTreeSet<String> = effect.keys()?.extract::<Vec<_>>()?.into_iter().collect();
    if keys.iter().map(String::as_str).collect::<BTreeSet<_>>()
        != ["op", "player", "drawer", "count", "private"]
            .into_iter()
            .collect()
    {
        return Ok(false);
    }
    let count = effect.get_item("count")?;
    let private = effect.get_item("private")?;
    let op = effect
        .get_item("op")?
        .extract::<String>()
        .unwrap_or_default();
    let player = effect
        .get_item("player")?
        .extract::<String>()
        .unwrap_or_default();
    let drawer = effect
        .get_item("drawer")?
        .extract::<String>()
        .unwrap_or_default();
    Ok(grammar::optional_draw_shape(
        &op,
        &player,
        &drawer,
        count.is_exact_instance_of::<PyInt>() && count.ge(1)?,
        private.is_exact_instance_of::<PyBool>() && private.is_truthy()?,
    ))
}

#[pyfunction]
fn native_opponent_creature_or_land_nonmana_draw(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case(concat!(
        "Whenever an opponent activates an ability of a creature or land that isn't a mana ability, ",
        "you may draw a card."
    ))
}

#[pyfunction]
#[pyo3(signature = (source_types, artifact_or_creature, creature_or_land))]
fn native_observed_nonmana_source_types(
    source_types: Option<Vec<String>>,
    artifact_or_creature: bool,
    creature_or_land: bool,
) -> Vec<&'static str> {
    // Compilation requests the eligible types. Activation capture intersects
    // that same ordered set with the original battlefield source's types.
    [
        ("artifact", artifact_or_creature),
        ("creature", artifact_or_creature || creature_or_land),
        ("land", creature_or_land),
    ]
    .into_iter()
    .filter_map(|(kind, observes)| {
        (observes
            && source_types
                .as_ref()
                .is_none_or(|types| types.iter().any(|value| value.as_str() == kind)))
        .then_some(kind)
    })
    .collect()
}

#[pyfunction]
fn native_opponent_battlefield_nonmana_activation_damage(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").replace('’', "'").eq_ignore_ascii_case(concat!(
        "Whenever an opponent activates an ability of an artifact, creature, or land on the battlefield, ",
        "if it isn't a mana ability, this creature deals 2 damage to that player."
    ))
}

#[pyfunction]
fn native_optional_controller_whole_hand_redraw_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "You may discard all the cards in your hand. If you do, draw that many cards.",
    )
}

#[pyfunction]
fn native_controlled_permanent_graveyard_energy_text(text: &str) -> bool {
    text.replace("} .", "}.").eq_ignore_ascii_case(
        "Whenever a permanent you control is put into a graveyard, you get {E}.",
    )
}

#[pyfunction]
fn native_energy_top_six_free_cast_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Look at the top six cards of your library. You may cast a spell from among them without paying ",
        "its mana cost. Put the rest on the bottom of your library in a random order."
    ))
}

#[pyfunction]
fn private_hand_top_text(text: &str) -> Option<(usize, &'static str)> {
    match text.to_ascii_lowercase().as_str() {
        "look at the top three cards of your library. put one of those cards into your hand, one on top of your library, and one on the bottom of your library." => {
            Some((3, "library_top_then_bottom"))
        }
        "look at the top five cards of your library. put one of them into your hand and the rest on top of your library in any order." => {
            Some((5, "library_top"))
        }
        _ => None,
    }
}

#[pyfunction]
fn private_hand_top_count(destination: &str, looked: usize, selected: usize) -> Option<usize> {
    if selected != looked.min(1) {
        return None;
    }
    let rest = looked - selected;
    match destination {
        "library_top_then_bottom" if looked <= 3 => Some(rest.min(1)),
        "library_top" if looked <= 5 => Some(rest),
        _ => None,
    }
}

#[pyfunction]
fn native_revealed_top_creature_or_graveyard_text(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case(concat!(
        "Reveal the top card of your library. If it's a creature card, put it into your hand. ",
        "Otherwise, you may put it into your graveyard."
    ))
}

#[pyfunction]
fn is_entry_chosen_opponent_hand_surplus_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "When this creature enters, choose an opponent. If that player has more cards in hand ",
            "than you, draw cards equal to the difference."
        ))
}

#[pyfunction]
fn chosen_opponent_hand_surpluses(
    own: usize,
    opponents: Vec<(String, usize)>,
) -> Vec<(String, usize)> {
    opponents
        .into_iter()
        .map(|(seat, count)| (seat, count.saturating_sub(own)))
        .collect()
}

#[pyfunction]
fn native_attached_player_draw_result(text: &str) -> Option<(&'static str, bool)> {
    match text.trim().to_ascii_lowercase().as_str() {
        "whenever enchanted opponent draws a card, you may draw a card." => {
            Some(("you may draw a card.", true))
        }
        "whenever enchanted player draws a card, they lose 2 life and you gain 2 life." => {
            Some(("they lose 2 life and you gain 2 life.", false))
        }
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_attached_player_draw_result,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        is_entry_chosen_opponent_hand_surplus_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(private_hand_top_text, module)?)?;
    module.add_function(wrap_pyfunction!(private_hand_top_count, module)?)?;
    module.add_function(wrap_pyfunction!(chosen_opponent_hand_surpluses, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_revealed_top_creature_or_graveyard_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_controlled_permanent_graveyard_energy_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_energy_top_six_free_cast_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_optional_controller_whole_hand_redraw_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(event_optional_draw_route, module)?)?;
    module.add_function(wrap_pyfunction!(tempting_draw_token_definition, module)?)?;
    module.add_function(wrap_pyfunction!(
        tempting_announced_token_definition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        validate_defender_optional_draw_leaf,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_creature_or_land_nonmana_draw,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_observed_nonmana_source_types,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_battlefield_nonmana_activation_damage,
        module
    )?)?;
    Ok(())
}
