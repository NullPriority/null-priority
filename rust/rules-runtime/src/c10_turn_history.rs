use pyo3::prelude::*;
use pyo3::types::{PyModule, PyString};

use crate::python_scalar_bridge::{Value, exact_fields, exact_int, get, map};

#[pyfunction]
fn native_blocking_requirement_wire(value: &Value<'_>) -> PyResult<bool> {
    if !map(value)?
        || !exact_fields(
            value,
            &["schema_version", "requirement_id", "attacker", "blocker"],
        )?
    {
        return Ok(false);
    }
    let version = get(value, "schema_version")?;
    let blocker = get(value, "blocker")?;
    if blocker.is_none() {
        exact_int(&version, 2)
    } else {
        exact_int(&version, 1)
    }
}

#[pyfunction]
fn native_hybrid_combat_child(value: &Value<'_>) -> PyResult<bool> {
    if !map(value)?
        || !exact_fields(value, &["op", "schema_version", "card"])?
        || !get(value, "op")?.eq("double_power_require_block_this_combat")?
        || !exact_int(&get(value, "schema_version")?, 1)?
    {
        return Ok(false);
    }
    let card = get(value, "card")?;
    Ok(card.is_exact_instance_of::<PyString>() && card.is_truthy()?)
}

#[pyfunction]
fn native_fight_or_block_draw_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "whenever one or more creatures you control fight or become blocked, draw a card.",
    )
}

#[pyfunction]
fn native_hybrid_combat_payment_text(text: &str) -> bool {
    let lower = text.to_lowercase();
    let base = "at the beginning of combat on your turn, you may pay {2}{r/g}. if you do, double target creature's power until end of turn. that creature must be blocked this combat if able.";
    lower == base || lower == format!("{base} ({{r/g}} can be paid with either {{r}} or {{g}}.)")
}

#[pyfunction]
fn native_fight_or_block_group_qualifies(
    actor: &str,
    participants: Vec<(String, String)>,
) -> Option<bool> {
    if actor.is_empty() {
        return None;
    }
    let mut seen = std::collections::BTreeSet::new();
    let mut matched = false;
    for (controller, identity) in participants {
        if controller.is_empty() || identity.is_empty() || !seen.insert(identity) {
            return None;
        }
        matched |= controller == actor;
    }
    Some(matched)
}

#[pyfunction]
fn native_sacrificed_equipment_result_source(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest = lower
        .strip_prefix("target creature you control gains indestructible until end of turn. put ")?;
    let (source, suffix) = rest
        .split_once("'s counters on that creature and attach an equipment that was attached to ")?;
    if source.is_empty() || suffix.strip_suffix(" to that creature.")? != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyfunction]
fn native_sacrificed_source_facts_valid(
    counters: Vec<(String, i64)>,
    equipment: Vec<(String, String)>,
) -> bool {
    let mut counter_names = std::collections::BTreeSet::new();
    let mut references = std::collections::BTreeSet::new();
    let mut identities = std::collections::BTreeSet::new();
    counters
        .into_iter()
        .all(|(name, amount)| !name.is_empty() && amount > 0 && counter_names.insert(name))
        && equipment.into_iter().all(|(reference, identity)| {
            !reference.is_empty()
                && !identity.is_empty()
                && references.insert(reference)
                && identities.insert(identity)
        })
}

#[pyfunction]
fn native_remove_defensive_opponents_text(text: &str) -> bool {
    text.to_lowercase()
        == "permanents your opponents control lose hexproof, indestructible, protection, shroud, and ward until end of turn."
}

#[pyfunction]
fn native_opponent_target_bounty_text(text: &str) -> bool {
    text.to_lowercase()
        == "whenever a creature an opponent controls becomes the target of a spell or ability you control, put a bounty counter on that creature."
}

#[pyfunction]
fn native_defensive_keyword_survivors(
    labels: Vec<String>,
    typed_defenses: Vec<bool>,
) -> (Vec<usize>, Vec<usize>) {
    let labels = labels
        .into_iter()
        .enumerate()
        .filter_map(|(index, label)| {
            let value = label.to_lowercase();
            let removed = value == "hexproof"
                || value.starts_with("hexproof from ")
                || value == "indestructible"
                || value == "shroud"
                || value == "protection"
                || value.starts_with("protection from ")
                || value == "ward"
                || value.starts_with("ward ")
                || value.starts_with("ward—")
                || value.starts_with("ward— ");
            if removed { None } else { Some(index) }
        })
        .collect();
    let fragments = typed_defenses
        .into_iter()
        .enumerate()
        .filter_map(|(index, remove)| if remove { None } else { Some(index) })
        .collect();
    (labels, fragments)
}

#[pyfunction]
fn native_reveal_shrine_entry_shuffle_text(text: &str) -> bool {
    text.to_lowercase()
        == "reveal cards from the top of your library until you reveal a shrine card. you may put that card onto the battlefield. then shuffle."
}

#[pyfunction]
fn native_shrine_card_matches(subtypes: Vec<String>, physical: bool) -> bool {
    physical
        && subtypes
            .iter()
            .any(|value| value.eq_ignore_ascii_case("shrine"))
}

#[pyfunction]
fn native_nonspirit_block_clause(text: &str) -> bool {
    text.to_lowercase() == "this creature can't block or be blocked by non-spirit creatures."
}

#[pyfunction]
fn native_pirate_damage_control_text(text: &str) -> bool {
    text.to_lowercase()
        == "gain control of target nonland permanent controlled by a player who was dealt combat damage by three or more pirates this turn."
}

#[pyfunction]
fn native_distinct_pirates_damaged_player(
    target: &str,
    rows: Vec<(String, String, bool, bool, i64)>,
) -> Option<usize> {
    let mut identities = std::collections::BTreeSet::new();
    for (player, identity, combat, pirate, amount) in rows {
        if player.is_empty() || amount < 0 {
            return None;
        }
        if player == target && combat && pirate && amount > 0 {
            if identity.is_empty() {
                return None;
            }
            identities.insert(identity);
        }
    }
    Some(identities.len())
}

#[pyfunction]
fn native_optional_plot_hand_text(text: &str) -> bool {
    let value = text.to_lowercase();
    let base = "you may exile a nonland card with mana value 3 or less from your hand. if you do, it becomes plotted.";
    value == base
        || value
            == format!(
                "{base} (you may cast it as a sorcery on a later turn without paying its mana cost.)"
            )
}

#[pyfunction]
fn native_plot_hand_eligible(types: Vec<String>, mana_value: f64, physical: bool) -> bool {
    physical
        && mana_value.is_finite()
        && (0.0..=3.0).contains(&mana_value)
        && !types.iter().any(|value| value.eq_ignore_ascii_case("land"))
}

#[pyfunction]
fn native_eminence_dragon_source(text: &str) -> Option<String> {
    crate::eminence_sphinx_cost::parse_eminence_subtype_source(text, "dragon")
}

#[pyfunction]
fn native_attack_draw_permanent_body(text: &str) -> bool {
    text.to_lowercase()
        == "draw that many cards, then you may put a permanent card from your hand onto the battlefield."
}

#[pyfunction]
fn native_attacking_subtype_count(
    actor: &str,
    subtype: &str,
    rows: Vec<(String, String, Vec<String>)>,
) -> Option<usize> {
    let mut identities = std::collections::BTreeSet::new();
    let mut count = 0;
    for (controller, identity, subtypes) in rows {
        if identity.is_empty() || !identities.insert(identity) {
            return None;
        }
        if controller == actor
            && subtypes
                .iter()
                .any(|value| value.eq_ignore_ascii_case(subtype))
        {
            count += 1;
        }
    }
    Some(count)
}

#[pyfunction]
fn native_treasure_saga_result(text: &str) -> bool {
    let value = text.to_lowercase();
    let base = "create a treasure token. then if you control four or more treasures, sacrifice this saga. if you do, create a 6/6 red dragon creature token with flying.";
    value == base
        || value
            == format!(
                "{base} (a treasure token is an artifact with \"{{t}}, sacrifice this token: add one mana of any color.\")"
            )
}

#[pyfunction]
fn native_has_four_controlled_treasures(
    actor: &str,
    rows: Vec<(String, bool, bool, Vec<String>)>,
) -> bool {
    rows.into_iter()
        .filter(|(controller, battlefield, phased, subtypes)| {
            controller == actor
                && *battlefield
                && !*phased
                && subtypes.iter().any(|v| v == "treasure")
        })
        .take(4)
        .count()
        >= 4
}

#[pyfunction]
fn native_saga_optional_death_source(prefix: &str) -> Option<String> {
    let lower = prefix.to_lowercase();
    let rest = lower.strip_prefix("when ")?;
    let source = rest.strip_suffix(" dies, ")?;
    if source.is_empty() {
        None
    } else {
        Some(source.to_owned())
    }
}

#[pyfunction]
fn native_saga_optional_return_mode(text: &str) -> u8 {
    match text.to_lowercase().as_str() {
        "return target saga or enchantment creature you control to its owner's hand." => 1,
        "return target saga card from your graveyard to your hand." => 2,
        _ => 0,
    }
}

#[pyfunction]
fn native_turn_life_repeat_mode(text: &str) -> u8 {
    match text.to_lowercase().as_str() {
        "target opponent loses life equal to the amount of life they lost this turn." => 1,
        "you gain life equal to the amount of life you gained this turn." => 2,
        _ => 0,
    }
}

#[pyfunction]
fn native_player_turn_life_sum(player: &str, rows: Vec<(String, i64)>) -> Option<i64> {
    let mut sum = 0_i64;
    for (recipient, amount) in rows {
        if recipient.is_empty() || amount < 0 {
            return None;
        }
        if recipient == player {
            sum = sum.checked_add(amount)?;
        }
    }
    Some(sum)
}

#[pyfunction]
fn is_prior_spell_cast_surcharge(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "Each spell a player casts costs {1} more to cast for each other spell that player has cast this turn.",
    )
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(is_prior_spell_cast_surcharge, module)?)?;
    module.add_function(wrap_pyfunction!(native_blocking_requirement_wire, module)?)?;
    module.add_function(wrap_pyfunction!(native_hybrid_combat_child, module)?)?;
    module.add_function(wrap_pyfunction!(native_fight_or_block_draw_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_hybrid_combat_payment_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_fight_or_block_group_qualifies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_sacrificed_equipment_result_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_sacrificed_source_facts_valid,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_remove_defensive_opponents_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_target_bounty_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_defensive_keyword_survivors,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_reveal_shrine_entry_shuffle_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_shrine_card_matches, module)?)?;
    module.add_function(wrap_pyfunction!(native_nonspirit_block_clause, module)?)?;
    module.add_function(wrap_pyfunction!(native_pirate_damage_control_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_distinct_pirates_damaged_player,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_optional_plot_hand_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_plot_hand_eligible, module)?)?;
    module.add_function(wrap_pyfunction!(native_eminence_dragon_source, module)?)?;
    module.add_function(wrap_pyfunction!(native_attack_draw_permanent_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_attacking_subtype_count, module)?)?;
    module.add_function(wrap_pyfunction!(native_treasure_saga_result, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_has_four_controlled_treasures,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_saga_optional_death_source, module)?)?;
    module.add_function(wrap_pyfunction!(native_saga_optional_return_mode, module)?)?;
    module.add_function(wrap_pyfunction!(native_turn_life_repeat_mode, module)?)?;
    module.add_function(wrap_pyfunction!(native_player_turn_life_sum, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sums_only_the_named_player_and_rejects_bad_amounts() {
        assert_eq!(
            native_player_turn_life_sum(
                "B",
                vec![("A".into(), 4), ("B".into(), 2), ("B".into(), 3)]
            ),
            Some(5)
        );
        assert_eq!(
            native_player_turn_life_sum("B", vec![("B".into(), -1)]),
            None
        );
        assert_eq!(native_player_turn_life_sum("B", vec![]), Some(0));
    }
}
