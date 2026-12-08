use pyo3::prelude::*;
use pyo3::types::PyModule;
use std::collections::BTreeSet;

#[pyfunction]
fn native_opponent_power_treasure_text(text: &str) -> bool {
    text.to_lowercase()
        == "create x treasure tokens, where x is the number of opponents who control a creature with power 4 or greater."
}

#[pyfunction]
fn native_opponent_power_treasure_count(
    actor: &str,
    seats: Vec<String>,
    creatures: Vec<(String, i64)>,
) -> usize {
    let opponents: BTreeSet<_> = seats.into_iter().filter(|seat| seat != actor).collect();
    creatures
        .into_iter()
        .filter(|(seat, power)| *power >= 4 && opponents.contains(seat))
        .map(|(seat, _)| seat)
        .collect::<BTreeSet<_>>()
        .len()
}

#[pyfunction]
fn native_opponent_artifact_enchantment_or_tapped_creature(
    types: Vec<String>,
    tapped: bool,
) -> bool {
    types
        .iter()
        .any(|kind| kind == "artifact" || kind == "enchantment")
        || (tapped && types.iter().any(|kind| kind == "creature"))
}

#[pyfunction]
fn native_yojimbo_exile_text(text: &str) -> bool {
    text.to_lowercase()
        == "exile target artifact, enchantment, or tapped creature an opponent controls."
}

#[pyfunction]
fn native_player_only_attack_tax(
    protected_player: bool,
    protected_planeswalker: bool,
    includes_planeswalkers: bool,
) -> bool {
    protected_player || (includes_planeswalkers && protected_planeswalker)
}

#[pyfunction]
fn native_player_only_attack_tax_amount(text: &str) -> Option<u16> {
    let body = text.replace('’', "'").to_ascii_lowercase();
    let amount = body
        .strip_prefix("creatures can't attack you unless their controller pays {")?
        .strip_suffix("} for each of those creatures.")?;
    if amount.starts_with('0') || !amount.bytes().all(|digit| digit.is_ascii_digit()) {
        return None;
    }
    amount.parse().ok()
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_opponent_power_treasure_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_power_treasure_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_artifact_enchantment_or_tapped_creature,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_yojimbo_exile_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_player_only_attack_tax, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_player_only_attack_tax_amount,
        module
    )?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn player_only_tax_does_not_cover_planeswalkers() {
        assert!(native_player_only_attack_tax(true, false, false));
        assert!(!native_player_only_attack_tax(false, true, false));
        assert!(native_player_only_attack_tax(false, true, true));
    }
}
