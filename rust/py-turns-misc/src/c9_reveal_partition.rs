use std::collections::BTreeMap;

use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyModule};

use np_python_bridge::python_scalar_bridge::{Value, get, map};

#[pyfunction]
fn native_cast_x_nonland_clause(text: &str) -> bool {
    text == concat!(
        "reveal the top X cards of your library. You may put a nonland permanent card with mana value ",
        "X or less from among them onto the battlefield. Then shuffle the rest into your library."
    )
}

#[pyfunction]
fn native_cast_x_nonland_eligible(types: Vec<String>, mana_value: f64, x: u64) -> bool {
    mana_value <= x as f64
        && !types.iter().any(|t| t == "land")
        && types.iter().any(|t| {
            matches!(
                t.as_str(),
                "artifact" | "battle" | "creature" | "enchantment" | "planeswalker"
            )
        })
}

#[test]
fn nonland_prefix_excludes_land_creatures_and_expensive_cards() {
    assert!(native_cast_x_nonland_eligible(vec!["battle".into()], 2., 2));
    assert!(!native_cast_x_nonland_eligible(
        vec!["creature".into(), "land".into()],
        0.,
        2
    ));
    assert!(!native_cast_x_nonland_eligible(
        vec!["artifact".into()],
        3.,
        2
    ));
    assert!(!native_cast_x_nonland_clause(
        "reveal the top X cards of your library."
    ));
}

fn matches_nonzero_mana(mana: &Value<'_>, expected: Vec<(String, i64)>) -> PyResult<bool> {
    if !map(mana)? {
        return Ok(false);
    }
    let mut actual = BTreeMap::new();
    for key in mana.try_iter()? {
        let key = key?.extract::<String>()?;
        let amount = get(mana, &key)?;
        if !amount.is_exact_instance_of::<PyInt>() {
            return Ok(false);
        }
        let amount = amount.extract::<i64>()?;
        if amount < 0 {
            return Ok(false);
        }
        if amount > 0 {
            actual.insert(key, amount);
        }
    }
    Ok(actual == expected.into_iter().collect())
}

/// Compare the existing typed activation with an explicit closed profile.
#[pyfunction]
fn native_fixed_activation_profile<'py>(
    ability: &Value<'py>,
    choices: &Value<'py>,
    mana: Vec<(String, i64)>,
    enabled: Vec<String>,
    empty: Vec<String>,
    absent: Vec<String>,
) -> PyResult<bool> {
    if !ability.getattr("zones")?.eq(("battlefield",))?
        || !ability.getattr("choices")?.eq(choices)?
        || !matches_nonzero_mana(&ability.getattr("mana")?, mana)?
    {
        return Ok(false);
    }
    for field in enabled {
        if !ability
            .getattr(field.as_str())?
            .is(&PyBool::new(ability.py(), true))
        {
            return Ok(false);
        }
    }
    for field in empty {
        if ability.getattr(field.as_str())?.is_truthy()? {
            return Ok(false);
        }
    }
    for field in absent {
        if !ability.getattr(field.as_str())?.is_none() {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn native_nonzero_mana_profile(mana: &Value<'_>, expected: Vec<(String, i64)>) -> PyResult<bool> {
    matches_nonzero_mana(mana, expected)
}

/// Bound a top-to-bottom revealed prefix by the number of matching cards.
/// The host supplies immutable facts for the original library incarnation.
#[pyfunction]
fn native_reveal_until_count(matches: Vec<bool>, amount: usize) -> (Vec<usize>, Vec<usize>) {
    let mut selected = Vec::new();
    let mut remainder = Vec::new();
    if amount == 0 {
        return (selected, remainder);
    }
    for (index, matched) in matches.into_iter().enumerate() {
        if matched {
            selected.push(index);
        } else {
            remainder.push(index);
        }
        if selected.len() == amount {
            break;
        }
    }
    (selected, remainder)
}

#[pyfunction]
fn native_reveal_until_creatures_clause(text: &str) -> bool {
    text.to_lowercase()
        == "reveal cards from the top of your library until you reveal x creature cards. put all creature cards revealed this way into your graveyard, then put the rest on the bottom of your library in a random order."
}

#[pyfunction]
fn native_contract_token_trigger_source(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest = lower.strip_prefix("whenever ")?;
    let suffix = " enters or attacks, create a white aura enchantment token named contract attached to target creature an opponent controls. the token has enchant creature and \"whenever enchanted creature attacks, it gets +2/+0 until end of turn if it's attacking one of your opponents. otherwise, its controller loses 2 life.\"";
    let source = rest.strip_suffix(suffix)?;
    if source.is_empty() {
        None
    } else {
        Some(source.to_owned())
    }
}

#[pyfunction]
fn native_contract_attack_body(text: &str) -> bool {
    text.to_lowercase()
        == "it gets +2/+0 until end of turn if it's attacking one of your opponents. otherwise, its controller loses 2 life."
}

#[pyfunction]
fn native_contract_attacks_opponent(controller: &str, target: &str, active: Vec<String>) -> bool {
    target != controller && active.iter().any(|seat| seat == target)
}

#[pyfunction]
fn native_player_graveyard_shuffle_text(text: &str) -> Option<usize> {
    match text
        .to_ascii_lowercase()
        .strip_prefix("target player shuffles up to ")?
        .strip_suffix(" target cards from their graveyard into their library.")?
    {
        "two" => Some(2),
        "three" => Some(3),
        "four" => Some(4),
        _ => None,
    }
}

#[pyfunction]
fn native_owner_library_graveyard_shuffle_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(
            "When this card is put into your graveyard from your library, shuffle your graveyard into your library.",
        )
}

#[pyfunction]
fn native_mixed_target_pizza_result(text: &str) -> bool {
    text.to_lowercase()
        == "target player gains 3 life and draws a card. each of your opponents discards a card. this artifact deals 3 damage to any target. put three +1/+1 counters on up to one target creature."
}

#[pyfunction]
fn native_legendary_graveyard_exile_cost(text: &str) -> bool {
    text.to_lowercase() == "exile two legendary cards from your graveyard"
}

#[pyfunction]
fn native_legendary_graveyard_play_text(cost: &str, effect: &str) -> bool {
    cost.to_lowercase() == "exile two legendary cards from your graveyard"
        && effect.to_lowercase()
            == "until end of turn, each legendary card in your graveyard gains \"you may play this card from your graveyard.\""
}

#[pyfunction]
fn native_temur_sultai_faction_family(entry: &str, first: &str, second: &str) -> bool {
    entry.to_lowercase() == "as this enchantment enters, choose temur or sultai."
        && first.to_lowercase()
            == "• temur — whenever you cast an instant or sorcery spell, target player mills four cards."
        && second.to_lowercase() == "• sultai — you may play lands from your graveyard."
}

#[pyfunction]
fn native_loot_discard_spell_life_text(text: &str) -> bool {
    text.to_lowercase()
        == "draw a card, then discard a card. if you discarded an instant or sorcery card this way, each opponent loses 1 life and you gain 1 life."
}

#[pyfunction]
fn native_discarded_spell_qualifies(actual_discard: bool, types: Vec<String>) -> bool {
    actual_discard
        && types
            .iter()
            .any(|value| value == "instant" || value == "sorcery")
}

#[pyfunction]
fn native_source_sac_graveyard_cast_text(text: &str) -> bool {
    let value = text.to_lowercase();
    let base = "you may cast target instant or sorcery card from your graveyard this turn. if that spell would be put into your graveyard, exile it instead.";
    value == base || value == format!("{base} activate only as a sorcery.")
}

#[pyfunction]
fn native_exile_creature_mana_line(text: &str) -> bool {
    text.to_lowercase()
        == "exile a creature you control: add x mana of any one color, where x is 1 plus the exiled creature's mana value. spend this mana only to cast creature spells."
}

#[pyfunction]
fn native_exile_creature_mana_amount(value: i64) -> Option<i64> {
    if value < 0 {
        return None;
    }
    value.checked_add(1)
}

#[pyfunction]
fn native_exile_creature_mana_plan(
    selected: &str,
    color: &str,
    rows: Vec<(String, String, bool, bool, i64)>,
) -> Option<(String, String, String, i64)> {
    if !matches!(color, "W" | "U" | "B" | "R" | "G") {
        return None;
    }
    let mut candidates = rows
        .into_iter()
        .filter(|(reference, _, controlled, creature, value)| {
            reference == selected && *controlled && *creature && *value >= 0
        });
    let (reference, identity, _, _, value) = candidates.next()?;
    if reference.is_empty() || identity.is_empty() || candidates.next().is_some() {
        return None;
    }
    Some((
        reference,
        identity,
        color.to_owned(),
        native_exile_creature_mana_amount(value)?,
    ))
}

#[pyfunction]
fn native_damage_discard_sacrifice_source(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let suffix = " deals 7 damage to target player or planeswalker. that player or that planeswalker's controller discards seven cards, then sacrifices seven permanents of their choice.";
    let source = lower.strip_suffix(suffix)?;
    if source.is_empty() {
        None
    } else {
        Some(source.to_owned())
    }
}

#[pyfunction]
fn native_red_green_mana_token_creation(text: &str) -> bool {
    matches!(
        text.to_lowercase().as_str(),
        "create a heartwood token."
            | "create a heartwood token. (it's a red and green artifact with \"{t}: add {r} or {g}.\")"
    )
}

#[pyfunction]
fn native_source_combat_threshold_loot(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(
        "Draw a card. Then discard a card unless there are seven or more cards in your graveyard.",
    )
}

#[pyfunction]
fn native_controller_scry_or_surveil_draw(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("Whenever you scry or surveil, draw a card.")
}

#[pyfunction]
fn native_red_green_mana_token_outputs() -> Vec<(String, u8)> {
    vec![("R".into(), 1), ("G".into(), 1)]
}

#[pyfunction]
fn native_rolled_combat_counter_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "roll a d20. when you do, put x +1/+1 counters on each of up to two target creatures, ",
        "where x is the result."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_rolled_combat_counter_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_fixed_activation_profile, module)?)?;
    module.add_function(wrap_pyfunction!(native_nonzero_mana_profile, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_contract_token_trigger_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_contract_attack_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_contract_attacks_opponent, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_player_graveyard_shuffle_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_owner_library_graveyard_shuffle_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_mixed_target_pizza_result, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_legendary_graveyard_exile_cost,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_legendary_graveyard_play_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_temur_sultai_faction_family,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_loot_discard_spell_life_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_discarded_spell_qualifies, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_source_sac_graveyard_cast_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_exile_creature_mana_line, module)?)?;
    module.add_function(wrap_pyfunction!(native_exile_creature_mana_plan, module)?)?;
    module.add_function(wrap_pyfunction!(native_exile_creature_mana_amount, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_damage_discard_sacrifice_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_red_green_mana_token_creation,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_source_combat_threshold_loot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_controller_scry_or_surveil_draw,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_red_green_mana_token_outputs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_cast_x_nonland_clause, module)?)?;
    module.add_function(wrap_pyfunction!(native_cast_x_nonland_eligible, module)?)?;
    module.add_function(wrap_pyfunction!(native_reveal_until_count, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_reveal_until_creatures_clause,
        module
    )?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn matching_prefix_stops_at_requested_count() {
        assert_eq!(
            native_reveal_until_count(vec![false, true, false, true, true], 2),
            (vec![1, 3], vec![0, 2])
        );
        assert_eq!(
            native_reveal_until_count(vec![false, true], 3),
            (vec![1], vec![0])
        );
        assert_eq!(
            native_reveal_until_count(vec![true, false], 0),
            (vec![], vec![])
        );
    }
    #[test]
    fn creature_exile_mana_plan_keeps_identity_and_value() {
        let row = ("card".to_owned(), "card@0".to_owned(), true, true, 3);
        assert_eq!(
            native_exile_creature_mana_plan("card", "G", vec![row.clone()]),
            Some(("card".into(), "card@0".into(), "G".into(), 4))
        );
        assert!(native_exile_creature_mana_plan("card", "C", vec![row.clone()]).is_none());
        assert!(native_exile_creature_mana_plan("card", "G", vec![row.clone(), row]).is_none());
        assert!(
            native_exile_creature_mana_plan(
                "card",
                "G",
                vec![("card".into(), "card@0".into(), true, false, 3)]
            )
            .is_none()
        );
    }
    #[test]
    fn grammar_does_not_conflate_reveal_destinations() {
        assert!(native_reveal_until_creatures_clause(
            "Reveal cards from the top of your library until you reveal X creature cards. Put all creature cards revealed this way into your graveyard, then put the rest on the bottom of your library in a random order."
        ));
        assert!(!native_reveal_until_creatures_clause(
            "Reveal cards from the top of your library until you reveal X creature cards. Put them into your hand."
        ));
    }
}
