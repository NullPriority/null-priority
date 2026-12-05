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

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(event_optional_draw_route, module)?)?;
    module.add_function(wrap_pyfunction!(tempting_draw_token_definition, module)?)?;
    module.add_function(wrap_pyfunction!(
        validate_defender_optional_draw_leaf,
        module
    )?)?;
    Ok(())
}
