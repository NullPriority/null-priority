use pyo3::prelude::*;
use pyo3::types::PyModule;

/// Only the printed compound combat trigger is admitted; source matching remains host-bound.
#[pyfunction]
fn native_combat_enchantment_copy_trigger(text: &str) -> Option<String> {
    let normalized = text.to_lowercase().replace('’', "'");
    let rest = normalized.strip_prefix("whenever ")?;
    let source = rest.strip_suffix(" or an enchanted creature you control deals combat damage to a player, you may create a token that's a copy of a nonlegendary enchantment you control. do this only once each turn.")?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyfunction]
fn native_combat_enchantment_copy_matches(
    same_source: bool,
    dealer_controlled: bool,
    dealer_creature: bool,
    enchanted: bool,
    combat: bool,
    player_recipient: bool,
    battlefield_source: bool,
) -> bool {
    combat
        && player_recipient
        && battlefield_source
        && (same_source || (dealer_controlled && dealer_creature && enchanted))
}

#[pyfunction]
fn native_combat_enchantment_copy_model(
    controlled: bool,
    battlefield: bool,
    phased: bool,
    enchantment: bool,
    legendary: bool,
) -> bool {
    controlled && battlefield && !phased && enchantment && !legendary
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_combat_enchantment_copy_trigger,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_combat_enchantment_copy_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_combat_enchantment_copy_model,
        module
    )?)?;
    Ok(())
}
