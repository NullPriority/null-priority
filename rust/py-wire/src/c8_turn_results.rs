use crate::python_canonical_wire::canonical_frozen_bytes;
use crate::python_frozen_value::freeze_rules_value;
use np_python_bridge::python_scalar_bridge::{Value, attr, get, map, string, truth};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyModule, PyTuple, PyType};
use std::collections::BTreeSet;

fn descriptor_fields_match<'py>(
    py: Python<'py>,
    pairs: &[(&str, &Value<'py>, &Value<'py>)],
) -> PyResult<bool> {
    let module = "quorune.replacement.immutable";
    let freeze_types = attr(py, module, "_FREEZE_TYPES")?.cast_into::<PyTuple>()?;
    let frozen_map = attr(py, module, "FrozenMap")?.cast_into::<PyType>()?;
    for &(field, actual, expected) in pairs {
        let label = string(py, field);
        let actual = freeze_rules_value(actual, &label, &freeze_types)?;
        let expected = freeze_rules_value(expected, &label, &freeze_types)?;
        let (Some(actual), Some(expected)) = (
            canonical_frozen_bytes(&actual, &frozen_map),
            canonical_frozen_bytes(&expected, &frozen_map),
        ) else {
            return Ok(false);
        };
        if actual.as_bytes() != expected.as_bytes() {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn native_turn_result_fields<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    expected_effects: &Value<'py>,
    expected_target: &Value<'py>,
) -> PyResult<bool> {
    descriptor_fields_match(
        effects.py(),
        &[
            ("effects", effects, expected_effects),
            ("target_schema", target, expected_target),
        ],
    )
}

/// Compare typed, canonical descriptor data and its original execution scope.
/// The host supplies the descriptors that it also uses to construct CardPrograms.
#[pyfunction]
#[pyo3(signature = (program, scope, descriptors, required_coverage, template=None))]
fn native_closed_turn_result<'py>(
    program: &Value<'py>,
    scope: (&str, &str, &str),
    descriptors: (Value<'py>, Value<'py>, Value<'py>),
    required_coverage: Vec<String>,
    template: Option<&str>,
) -> PyResult<bool> {
    let (prefix, event, zone) = scope;
    if !program
        .getattr("ability_id")?
        .extract::<String>()?
        .starts_with(prefix)
        || !program.getattr("event")?.eq(event)?
        || !program.getattr("active_zone")?.eq(zone)?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || truth(&program.getattr("handlers")?)?
    {
        return Ok(false);
    }
    let coverage = program.getattr("coverage")?;
    for tag in required_coverage {
        if !coverage.contains(tag)? {
            return Ok(false);
        }
    }
    if let Some(name) = template {
        if !get(&program.getattr("provenance")?, "template_id")?.eq(name)? {
            return Ok(false);
        }
    }
    descriptor_fields_match(
        program.py(),
        &[
            ("effects", &program.getattr("effects")?, &descriptors.0),
            (
                "target_schema",
                &program.getattr("target_schema")?,
                &descriptors.1,
            ),
            (
                "event_condition",
                &program.getattr("event_condition")?,
                &descriptors.2,
            ),
        ],
    )
}
#[pyfunction]
fn native_tymna_postcombat(text: &str) -> bool {
    text.to_lowercase()
        == "at the beginning of each of your postcombat main phases, you may pay x life, where x is the number of opponents that were dealt combat damage this turn. if you do, draw x cards."
}
#[pyfunction]
fn native_distinct_damaged_opponents(
    actor: &str,
    active: Vec<String>,
    rows: Vec<(String, bool, i64)>,
) -> usize {
    let seats: BTreeSet<_> = active.into_iter().filter(|seat| seat != actor).collect();
    rows.into_iter()
        .filter(|(seat, combat, amount)| *combat && *amount > 0 && seats.contains(seat))
        .map(|(seat, _, _)| seat)
        .collect::<BTreeSet<_>>()
        .len()
}
#[pyfunction]
fn native_small_creatures_cannot_block(text: &str) -> bool {
    text.to_lowercase() == "creatures with power 3 or less can't block this turn."
}
#[pyfunction]
fn native_bounded_stack_copy(text: &str) -> bool {
    text.to_lowercase()
        == "copy target instant or sorcery spell with mana value 4 or less. you may choose new targets for the copy."
}
#[pyfunction]
fn native_explosion_two_targets(text: &str) -> bool {
    text.to_lowercase() == "explosion deals x damage to any target. target player draws x cards."
}
#[pyfunction]
fn native_other_human_entry_indices(
    controller: &str,
    source: &str,
    rows: Vec<(String, String, Vec<String>)>,
) -> Vec<usize> {
    rows.into_iter()
        .enumerate()
        .filter_map(|(index, (actor, identity, subtypes))| {
            if actor == controller && identity != source && subtypes.iter().any(|v| v == "human") {
                Some(index)
            } else {
                None
            }
        })
        .collect()
}
#[pyfunction]
fn native_eowyn_human_entry_condition(text: &str) -> bool {
    text.to_lowercase() == "another human entered the battlefield under your control this turn"
}
#[pyfunction]
fn native_karazikar_attack_clause(text: &str) -> u8 {
    match text.to_lowercase().as_str() {
        "whenever you attack a player, tap target creature that player controls and goad it." => 1,
        "whenever an opponent attacks another one of your opponents, you and the attacking player each draw a card and lose 1 life." => {
            2
        }
        _ => 0,
    }
}
#[pyfunction]
fn native_karazikar_recipients(
    controller: &str,
    attacker: &str,
    active: Vec<String>,
) -> Vec<String> {
    active
        .into_iter()
        .filter(|seat| seat == controller || seat == attacker)
        .collect()
}
#[pyfunction]
fn native_scouring_swarm_body(text: &str) -> bool {
    text.to_lowercase()
        == "create a tapped token that's a copy of this creature if seven or more land cards are in your graveyard. otherwise, create a tapped 1/1 black insect creature token with flying."
}
#[pyfunction]
fn native_controller_discard_tapped_zombies_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("create that many tapped 2/2 black Zombie creature tokens.")
}

#[pyfunction]
fn native_discard_creature_paid_zombie(text: &str) -> bool {
    text.to_lowercase()
        == "whenever you discard a creature card, you may pay {2}{u}. if you do, create a tapped token that's a copy of that card, except it's a 4/4 black zombie."
}
#[pyfunction]
fn native_owner_library_mixed_text(text: &str) -> bool {
    text.to_lowercase()
        == "the owner of target spell, nonland permanent, or card in a graveyard puts it on their choice of the top or bottom of their library."
}
#[pyfunction]
fn native_entry_spell_owner_library_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "When this creature enters, choose up to one target creature spell or planeswalker spell. ",
        "Its owner puts it on their choice of the top or bottom of their library."
    ))
}
#[pyfunction]
fn native_owner_library_mixed_target(zone: &str, category: &str, is_land: bool) -> bool {
    matches!((zone, category), ("stack", "spell") | ("graveyard", "card"))
        || (zone == "battlefield" && category == "permanent" && !is_land)
}
#[pyfunction]
pub(super) fn native_library_edge_choice(value: &str) -> bool {
    matches!(value, "top" | "bottom")
}
/// Parse the closed list combining instant/sorcery types with two creature subtypes.
/// The caller validates both subtype terms against the pinned subtype vocabulary.
#[pyfunction]
fn native_instant_sorcery_subtype_spend_terms(tail: &str) -> Option<(&str, &str)> {
    let terms = tail
        .strip_prefix("cast instant, sorcery, ")?
        .strip_suffix(" spells")?;
    terms.split_once(", and ")
}

// CR 106.6, 116.2 and 702.6. Restrict the payment itself, not the source type.
#[pyfunction]
fn native_special_mana_restriction(marker: &str, tail: &str) -> Option<&'static str> {
    if marker == "this mana can't be spent to" && tail == "cast spells from your hand" {
        return Some("prohibit_spell_from_hand");
    }
    if marker == "spend this mana only on" && tail == "costs that contain {x}" {
        return Some("x_cost_only");
    }
    if marker != "spend this mana only to" {
        return None;
    }
    match tail {
        "turn permanents face up" => Some("turn_face_up_only"),
        "activate power-up abilities" => Some("power_up_only"),
        "cast kicked spells" => Some("kicked_spell_only"),
        "cast spells with mana value 5 or greater or spells with {x} in their mana costs" => {
            Some("spell_five_or_x")
        }
        "cast creature spells with mana value 4 or greater or creature spells with {x} in their mana costs" => {
            Some("creature_four_or_x")
        }
        "cast a spell from anywhere other than your hand" => Some("nonhand_spell_only"),
        "cast a spell from your graveyard" => Some("graveyard_spell_only"),
        "cast a spell with devoid" => Some("devoid_spell_only"),
        "cast your commander" => Some("commander_spell_only"),
        "cast a colorless spell, activate an ability of a colorless permanent, or pay a cost that contains {c}" => {
            Some("colorless_or_c_cost_only")
        }
        "cast spells you don't own" => Some("nonowned_spell_only"),
        "cast an instant or sorcery spell or a kicked spell" => Some("instant_sorcery_or_kicked"),
        "pay a disturb cost or cast an instant or sorcery spell" => {
            Some("instant_sorcery_or_disturb")
        }
        "cast face-down spells or to turn creatures face up" => {
            Some("face_down_or_turn_creature_up")
        }
        "cast colorless spells" => Some("colorless_spell_only"),
        "cast a colorless spell or to activate an ability" => Some("colorless_spell_or_ability"),
        "cast colorless eldrazi spells or activate abilities of colorless eldrazi" => {
            Some("colorless_eldrazi_spell_or_ability")
        }
        "cast an equipment spell or activate an equip ability" => Some("equipment_spell_or_equip"),
        _ => None,
    }
}

#[pyfunction]
fn native_special_mana_allowed(
    restriction: &str,
    context: &str,
    kind: &str,
    subtypes: Vec<String>,
    types: Vec<String>,
) -> bool {
    let flags = context
        .split(';')
        .find_map(|field| field.strip_prefix("cast-flags="))
        .unwrap_or("");
    let instant_or_sorcery = types
        .iter()
        .any(|t| matches!(t.as_str(), "instant" | "sorcery"));
    let value = context
        .split(';')
        .find_map(|field| field.strip_prefix("spell-cost="))
        .unwrap_or("");
    match restriction {
        "spell_five_or_x" => kind == "spell" && matches!(value, "5+" | "X"),
        "x_cost_only" => {
            (kind == "spell" && value == "X")
                || (kind == "ability" && context.split(';').any(|f| f == "has-x=1"))
        }
        "creature_four_or_x" => {
            kind == "spell"
                && matches!(value, "4" | "5+" | "X")
                && types.iter().any(|t| t == "creature")
        }
        "prohibit_spell_from_hand" => {
            kind != "spell" || context.split(';').any(|field| field == "nonhand=1")
        }
        "nonhand_spell_only" => {
            kind == "spell" && context.split(';').any(|field| field == "nonhand=1")
        }
        "graveyard_spell_only" => kind == "spell" && flags.contains('G'),
        "devoid_spell_only" => kind == "spell" && flags.contains('V'),
        "commander_spell_only" => kind == "spell" && flags.contains('M'),
        "colorless_or_c_cost_only" => {
            (kind == "spell" && (context.ends_with(";spell-colors=") || flags.contains('C')))
                || (kind == "ability"
                    && (context.contains(";ability-colors=;")
                        || context.ends_with(";ability-colors=")
                        || context.split(';').any(|f| f == "has-c=1")))
        }
        "kicked_spell_only" => kind == "spell" && flags.contains('K'),
        "nonowned_spell_only" => kind == "spell" && flags.contains('F'),
        "instant_sorcery_or_kicked" => {
            kind == "spell" && (instant_or_sorcery || flags.contains('K'))
        }
        "instant_sorcery_or_disturb" => {
            kind == "spell" && (instant_or_sorcery || flags.contains('D'))
        }
        "turn_face_up_only" => matches!(
            context,
            "mana-turn-face-up-v1" | "mana-turn-creature-face-up-v1"
        ),
        "face_down_or_turn_creature_up" => {
            context == "mana-turn-creature-face-up-v1"
                || (kind == "spell" && context.ends_with(";face-down=1;spell-colors="))
        }
        "power_up_only" => kind == "ability" && context.ends_with(";power-up=1"),
        "colorless_spell_only" => kind == "spell" && context.ends_with(";spell-colors="),
        "colorless_spell_or_ability" => {
            matches!(kind, "ability" | "class_level")
                || (kind == "spell" && context.ends_with(";spell-colors="))
        }
        "colorless_eldrazi_spell_or_ability" => {
            let is_eldrazi = subtypes.iter().any(|s| s == "eldrazi");
            if kind == "spell" {
                is_eldrazi && context.ends_with(";spell-colors=")
            } else if kind == "ability" {
                is_eldrazi && context.split(';').any(|f| f == "ability-colors=")
            } else {
                false
            }
        }
        "equipment_spell_or_equip" => {
            (kind == "spell" && subtypes.iter().any(|s| s == "equipment"))
                || (kind == "ability" && context.ends_with(";equip=1"))
        }
        _ => false,
    }
}

#[pyfunction]
fn native_sorcerer_mana_restriction(text: &str) -> bool {
    text.to_lowercase()
        == "spend this mana only to cast an instant or sorcery spell or to gain a class level."
}
#[pyfunction]
fn native_sorcerer_mana_allowed(kind: &str, types: Vec<String>) -> bool {
    kind == "class_level"
        || (kind == "spell" && types.iter().any(|v| v == "instant" || v == "sorcery"))
}
#[pyfunction]
fn native_sorcerer_mana_effect(text: &str) -> bool {
    text.to_lowercase()
        == "add {u} or {r}. spend this mana only to cast an instant or sorcery spell or to gain a class level."
}
#[pyfunction]
fn native_class_level_candidate(effect: &str) -> bool {
    matches!(effect, "Level 2" | "Level 3")
}

#[pyfunction]
#[pyo3(signature = (ability, expected, types=None, subtypes=None))]
fn native_class_payment_profile(
    ability: &Value<'_>,
    expected: &Value<'_>,
    types: Option<Vec<String>>,
    subtypes: Option<Vec<String>>,
) -> PyResult<bool> {
    // CR 717.2c identifies the bar at activation. Accept legacy type
    // arguments for older callers even when the permanent changed type.
    let _ = (types, subtypes);
    for field in [
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "effect_text",
        "zones",
        "sorcery_speed",
        "mana",
        "activation_conditions",
    ] {
        if !ability.getattr(field)?.eq(expected.getattr(field)?)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn validates_class_mana_text(spec: &Value<'_>) -> PyResult<bool> {
    let text: String = spec.getattr("effect_text")?.extract()?;
    Ok(native_sorcerer_mana_effect(
        &text.split_whitespace().collect::<Vec<_>>().join(" "),
    ))
}

#[pyfunction]
fn native_class_restricted_mana_program(program: &Value<'_>, restriction: &str) -> PyResult<bool> {
    let py = program.py();
    let mut marked = false;
    for handler in program.getattr("handlers")?.try_iter()? {
        let handler = handler?;
        let modifier = get(&handler, "modifier")?;
        if map(&modifier)? {
            let fragments = get(&modifier, "add_ability_fragments")?;
            if !fragments.is_none() {
                for fragment in fragments.try_iter()? {
                    let fragment = fragment?;
                    if !map(&fragment)? || !get(&fragment, "kind")?.eq("granted_activated")? {
                        continue;
                    }
                    let value = get(&fragment, "value")?;
                    if !map(&value)? || !get(&value, "mana_spend_restriction")?.eq(restriction)? {
                        continue;
                    }
                    let spec = attr(
                        py,
                        "quorune.granted_activation_model",
                        "GrantedActivatedAbilitySpec",
                    )?
                    .call_method1("from_dict", (value,))?;
                    if !truth(&spec.getattr("mana_ability")?)? || !validates_class_mana_text(&spec)?
                    {
                        return Err(PyValueError::new_err("Restricted Class mana grant changed"));
                    }
                    marked = true;
                }
            }
        }
        let ability = get(&handler, "ability")?;
        if map(&ability)? && get(&ability, "spend_restriction")?.eq(restriction)? {
            let spec = attr(
                py,
                "quorune.fixed_mana_abilities",
                "FixedActivatedManaAbilitySpec",
            )?
            .call_method1("from_dict", (ability,))?;
            if !spec.getattr("spend_restriction")?.eq(restriction)?
                || !validates_class_mana_text(&spec)?
            {
                return Err(PyValueError::new_err("Class-level mana descriptor changed"));
            }
            marked = true;
        }
    }
    Ok(marked)
}
#[pyfunction]
fn native_sorcerer_cast_damage(text: &str) -> bool {
    text.to_lowercase()
        == "whenever you cast an instant or sorcery spell, that spell deals damage to each opponent equal to the number of instant and sorcery spells you've cast this turn."
}
#[pyfunction]
fn native_controller_instant_sorcery_cast_count(
    actor: &str,
    rows: Vec<(String, Vec<String>)>,
) -> usize {
    rows.into_iter()
        .filter(|(controller, types)| {
            controller == actor && types.iter().any(|v| v == "instant" || v == "sorcery")
        })
        .count()
}
#[pyfunction]
fn native_opponent_discard_then_mill_clauses(text: &str) -> Option<String> {
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let lower = text.to_ascii_lowercase();
    let suffix = concat!(
        " deals 1 damage to each opponent. each opponent discards a card, ",
        "then mills a card. you gain 1 life."
    );
    let source_length = lower.strip_suffix(suffix)?.len();
    let source = text.get(..source_length)?;
    if source.is_empty() {
        return None;
    }
    Some(format!(
        "{source} deals 1 damage to each opponent. Each opponent discards a card. \
         Each opponent mills a card. You gain 1 life."
    ))
}

#[pyfunction]
fn native_sacrifice_then_planeswalker_discard_subtype(text: &str) -> Option<String> {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase()
        .strip_prefix("each opponent sacrifices a creature of their choice. if you control a ")?
        .strip_suffix(" planeswalker, each opponent also discards a card.")
        .filter(|part| !part.is_empty() && part.bytes().all(|byte| byte.is_ascii_lowercase()))
        .map(str::to_owned)
}

#[pyfunction]
fn native_joined_sacrifice_return_clauses(text: &str) -> Option<(&'static str, &'static str)> {
    text.eq_ignore_ascii_case(concat!(
        "each opponent sacrifices a creature of their choice and you return ",
        "up to one target creature card from your graveyard to your hand."
    ))
    .then_some((
        "Each opponent sacrifices a creature of their choice.",
        "Return up to one target creature card from your graveyard to your hand.",
    ))
}

#[pyfunction]
fn native_subtype_pump_cantrip_text(text: &str) -> Option<String> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    let condition = normalized.strip_prefix(concat!(
        "target creature gains trample until end of turn. ",
        "it also gets +1/+0 until end of turn if you control "
    ))?;
    let subtype = condition
        .strip_prefix("a ")
        .or_else(|| condition.strip_prefix("an "))?
        .strip_suffix(". draw a card.")?;
    if subtype.is_empty()
        || !subtype
            .bytes()
            .all(|b| b.is_ascii_alphabetic() || b" -'".contains(&b))
    {
        return None;
    }
    Some(subtype.to_owned())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_subtype_pump_cantrip_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_closed_turn_result, module)?)?;
    module.add_function(wrap_pyfunction!(native_turn_result_fields, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_joined_sacrifice_return_clauses,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponent_discard_then_mill_clauses,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_sacrifice_then_planeswalker_discard_subtype,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_tymna_postcombat, module)?)?;
    module.add_function(wrap_pyfunction!(native_distinct_damaged_opponents, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_small_creatures_cannot_block,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_bounded_stack_copy, module)?)?;
    module.add_function(wrap_pyfunction!(native_explosion_two_targets, module)?)?;
    module.add_function(wrap_pyfunction!(native_other_human_entry_indices, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_eowyn_human_entry_condition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_karazikar_attack_clause, module)?)?;
    module.add_function(wrap_pyfunction!(native_karazikar_recipients, module)?)?;
    module.add_function(wrap_pyfunction!(native_scouring_swarm_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_controller_discard_tapped_zombies_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_discard_creature_paid_zombie,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_owner_library_mixed_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_owner_library_mixed_target, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_spell_owner_library_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_library_edge_choice, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_instant_sorcery_subtype_spend_terms,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_special_mana_restriction, module)?)?;
    module.add_function(wrap_pyfunction!(native_special_mana_allowed, module)?)?;
    module.add_function(wrap_pyfunction!(native_sorcerer_mana_restriction, module)?)?;
    module.add_function(wrap_pyfunction!(native_sorcerer_mana_allowed, module)?)?;
    module.add_function(wrap_pyfunction!(native_sorcerer_mana_effect, module)?)?;
    module.add_function(wrap_pyfunction!(native_class_level_candidate, module)?)?;
    module.add_function(wrap_pyfunction!(native_class_payment_profile, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_class_restricted_mana_program,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_sorcerer_cast_damage, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_controller_instant_sorcery_cast_count,
        module
    )?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn distinct_damage_counts_players_not_events() {
        let rows = vec![
            ("B".into(), true, 2),
            ("B".into(), true, 1),
            ("C".into(), false, 3),
            ("D".into(), true, 0),
        ];
        assert_eq!(
            native_distinct_damaged_opponents(
                "A",
                vec!["A".into(), "B".into(), "C".into(), "D".into()],
                rows
            ),
            1
        );
    }
    #[test]
    fn library_target_roles_keep_spell_and_graveyard_card_but_reject_battlefield_land() {
        assert!(native_owner_library_mixed_target("stack", "spell", true));
        assert!(native_owner_library_mixed_target("graveyard", "card", true));
        assert!(!native_owner_library_mixed_target(
            "battlefield",
            "permanent",
            true
        ));
        assert!(native_library_edge_choice("bottom"));
        assert!(!native_library_edge_choice("middle"));
    }
    #[test]
    fn humans_and_casts_use_original_seats_and_types() {
        let entries = vec![
            ("A".into(), "source@1".into(), vec!["human".into()]),
            ("A".into(), "other@1".into(), vec!["human".into()]),
            ("B".into(), "enemy@1".into(), vec!["human".into()]),
        ];
        assert_eq!(
            native_other_human_entry_indices("A", "source@1", entries),
            vec![1]
        );
        assert_eq!(
            native_controller_instant_sorcery_cast_count(
                "A",
                vec![
                    ("A".into(), vec!["instant".into()]),
                    ("A".into(), vec!["sorcery".into()]),
                    ("B".into(), vec!["instant".into()])
                ]
            ),
            2
        );
    }
    #[test]
    fn class_mana_accepts_only_exact_spend_roles() {
        assert!(native_sorcerer_mana_allowed("class_level", vec![]));
        assert!(native_sorcerer_mana_allowed(
            "spell",
            vec!["instant".into()]
        ));
        assert!(!native_sorcerer_mana_allowed(
            "ability",
            vec!["class".into()]
        ));
        assert!(!native_sorcerer_mana_allowed(
            "spell",
            vec!["creature".into()]
        ));
    }
}
