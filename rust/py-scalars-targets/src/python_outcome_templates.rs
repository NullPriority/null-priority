//! Closed printed prevention and outcome templates.

use pyo3::prelude::*;
use pyo3::types::PyBool;

use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, fields, optional, string, truth, tuple, values,
};

const REGEX: &str = "quorune.compiler.regex_working_set";
const PREVENTION: &str = "quorune.damage_prevention_permission";

fn matches<'py>(py: Python<'py>, pattern: &str, text: &str) -> Optional<'py> {
    Ok(optional(call(
        py,
        REGEX,
        "fullmatch",
        (pattern, text, attr(py, REGEX, "I")?),
        None,
    )?))
}

fn normalize(py: Python<'_>, text: &str) -> PyResult<String> {
    string(py, " ")
        .call_method1("join", (string(py, text).call_method0("split")?,))?
        .extract()
}

fn simple<'py>(name: Value<'py>, effects: &[Value<'py>]) -> PyResult<Value<'py>> {
    let py = name.py();
    tuple(
        py,
        &[
            name,
            tuple(py, effects)?,
            py.None().into_bound(py),
            tuple(py, &[])?,
        ],
    )
}

#[pyclass]
pub(crate) struct OutcomeTemplates;

#[pymethods]
impl OutcomeTemplates {
    #[staticmethod]
    fn opponent_hand_threshold_draw_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(
            "Draw an additional card for each opponent who has one or fewer cards in hand.",
        )
    }

    #[staticmethod]
    fn opponents_with_at_most_one_card(
        controller: &str,
        hand_sizes: Vec<(String, usize)>,
    ) -> usize {
        hand_sizes
            .iter()
            .filter(|(seat, size)| seat.as_str() != controller && *size <= 1)
            .count()
    }

    #[staticmethod]
    fn attack_treasure_d20_table(rows: Vec<String>) -> bool {
        let expected = [
            "Whenever this creature attacks, roll a d20.",
            "1—9 | Create a Treasure token.",
            "10—19 | Create two Treasure tokens.",
            "20 | Create three Treasure tokens.",
        ];
        rows.len() == expected.len()
            && rows.iter().zip(expected).all(|(actual, expected)| {
                actual
                    .split_whitespace()
                    .collect::<Vec<_>>()
                    .join(" ")
                    .replace('–', "—")
                    .eq_ignore_ascii_case(expected)
            })
    }

    #[staticmethod]
    fn target_opponent_draw_loss_emblem_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Target opponent gets an emblem with \"Whenever a player draws a card, ",
            "you lose 2 life.\""
        ))
    }

    #[staticmethod]
    fn attack_treasure_d20_quantity(result: i64) -> i64 {
        match result {
            1..=9 => 1,
            10..=19 => 2,
            20 => 3,
            _ => 0,
        }
    }

    #[staticmethod]
    fn source_counter_state_result(text: &str, type_line: &str) -> Option<&'static str> {
        if type_line
            .split_whitespace()
            .any(|word| word.eq_ignore_ascii_case("enchantment"))
            && text.eq_ignore_ascii_case(
                "When there are nine or more incarnation counters on this enchantment, exile it.",
            )
        {
            return Some("incarnation-exile");
        }
        let printed_types = type_line.split('—').next().unwrap_or_default();
        if printed_types
            .split_whitespace()
            .any(|word| word.eq_ignore_ascii_case("artifact"))
            && text.eq_ignore_ascii_case(
                "When this artifact has twenty or more charge counters on it, you win the game.",
            )
        {
            return Some("charge-win");
        }
        None
    }

    #[staticmethod]
    fn faerie_or_wizard_permanent_cast_copy_text(text: &str) -> bool {
        text.eq_ignore_ascii_case("Whenever you cast a Faerie or Wizard permanent spell, copy it.")
    }

    #[staticmethod]
    fn second_cast_nonlegendary_spell_copy_text(text: &str) -> bool {
        let text = text.replace('’', "'");
        text.eq_ignore_ascii_case(
            "Copy it, except the copy isn't legendary. You may choose new targets for the copy.",
        )
    }

    #[staticmethod]
    fn forest_play_from_own_graveyard_text(text: &str) -> bool {
        text.eq_ignore_ascii_case("You may play Forests from your graveyard.")
    }

    #[staticmethod]
    fn static_damage_unpreventability_handler<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        let raw: String = string(py, text).call_method0("strip")?.extract()?;
        let frames = [
            (r"Damage can't be prevented\.?", "global"),
            (r"Combat damage can['’]t be prevented\.?", "all_combat"),
            (
                r"Damage (?:that would be )?dealt by this creature can't be prevented\.?",
                "self",
            ),
            (
                r"Combat damage (?:that would be )?dealt by creatures you control can't be prevented\.?",
                "controller_creatures_combat",
            ),
        ];
        for (pattern, scope) in frames {
            if matches(py, pattern, &raw)?.is_none() {
                continue;
            }
            let spec = call(
                py,
                PREVENTION,
                "StaticUnpreventableDamageSpec",
                (scope,),
                None,
            )?;
            let rule = fields!(py, "handler_id" => attr(py, PREVENTION, "UNPREVENTABLE_HANDLER")?, "schema_version" => 1,
                "event" => attr(py, PREVENTION, "UNPREVENTABLE_EVENT")?, "rule" => spec.call_method0("to_dict")?);
            return Ok(Some(tuple(
                py,
                &[
                    string(py, &format!("static-unpreventable-damage-{scope}-v1")),
                    rule.into_any(),
                    spec.getattr("capability_dependencies")?,
                ],
            )?));
        }
        Ok(None)
    }
    #[staticmethod]
    fn instant_sorcery_retarget_and_copy_text(text: &str) -> bool {
        text.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case(concat!(
                "You may choose new targets for target instant or sorcery spell. ",
                "Then copy that spell. You may choose new targets for the copy."
            ))
    }

    #[staticmethod]
    fn creature_mill_token_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Whenever a player mills one or more creature cards, ",
            "you create a 1/1 black Horror creature token."
        ))
    }

    #[staticmethod]
    fn public_mill_groups(rows: Vec<(String, Vec<Vec<String>>)>) -> (usize, Vec<String>) {
        let mut nonlands = 0;
        let mut creature_players = Vec::new();
        for (player, cards) in rows {
            let mut creature = false;
            for types in cards {
                nonlands += usize::from(!types.iter().any(|kind| kind == "land"));
                creature |= types.iter().any(|kind| kind == "creature");
            }
            if creature {
                creature_players.push(player);
            }
        }
        (nonlands, creature_players)
    }

    #[staticmethod]
    fn committed_nonland_mill_optional_token_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Whenever one or more nonland cards are milled, you may create that many ",
            "2/2 black Zombie Mutant creature tokens. Do this only once each turn."
        ))
    }

    #[staticmethod]
    fn committed_nonland_mill_draw_counter_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Whenever one or more nonland cards are milled, ",
            "draw a card, then put a +1/+1 counter on this creature."
        ))
    }

    #[staticmethod]
    fn shuffled_top_free_spell_text(normalized: &str) -> bool {
        normalized
            == concat!(
                "shuffle your library. then exile the top card of your library. ",
                "until end of turn, you may play that card without paying its mana cost.",
            )
    }

    #[staticmethod]
    fn saga_control_each_opponent_ring_text(text: &str) -> bool {
        text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
            "For each opponent, gain control of up to one target creature that player controls until end of turn. ",
            "Untap those creatures. They gain haste until end of turn. The Ring tempts you."
        ))
    }

    #[staticmethod]
    fn turn_damage_prevention_template<'py>(
        py: Python<'py>,
        text: &str,
        name: &Value<'py>,
        permanent: &Value<'py>,
    ) -> Optional<'py> {
        if !permanent.is(&PyBool::new(py, false)) {
            return Ok(None);
        }
        let normalized = normalize(py, text)?;
        if matches(py, concat!(r"You win the game if you control a land of each basic land type ",
            r"and a creature of each color\.?"), &normalized)?.is_some()
            || matches(py, concat!(r"If you control a land of every basic land type and a creature of every color, ",
                r"you win the game\.?"), &normalized)?.is_some() {
            let owner = "quorune.rules.upkeep_game_win";
            return Ok(Some(simple(attr(py, owner, "COLLECTIVE_RESOLUTION_WIN_TEMPLATE")?,
                &[call(py, owner, "collective_resolution_win_effect", (), None)?])?));
        }
        if matches(py, concat!(r"You can['’]t lose the game this turn and your opponents can['’]t win the game this turn\. ",
            r"Until end of turn, damage that would reduce your life total to less than 1 reduces it to 1 instead\.?"), &normalized)?.is_some() {
            let owner = "quorune.rules.turn_match_outcome_protection";
            return Ok(Some(simple(attr(py, owner, "TURN_OUTCOME_TEMPLATE")?,
                &[call(py, owner, "turn_match_outcome_protection", (), None)?])?));
        }
        if matches(py, r"Damage can't be prevented this turn\.?", &normalized)?.is_some() {
            return Ok(Some(simple(
                string(py, "damage-turn-prevention-prohibition-v1"),
                &[call(
                    py,
                    PREVENTION,
                    "temporary_damage_prevention_prohibition",
                    (),
                    None,
                )?],
            )?));
        }
        let Some(matched) = matches(
            py,
            r"Players can't gain life this turn\. Damage can't be prevented this turn\. (?P<damage>.+)",
            &normalized,
        )?
        else {
            return Ok(None);
        };
        let snipped = call(
            py,
            REGEX,
            "subn",
            (
                r" \(Shield counters don't prevent this damage as they're removed\.\)$",
                "",
                matched.get_item("damage")?,
            ),
            Some(&fields!(py, "flags" => attr(py, REGEX, "I")?)),
        )?;
        let damage = "quorune.compiler.damage_templates";
        let parsed = call(
            py,
            damage,
            "fixed_damage_effect_template",
            (snipped.get_item(0)?,),
            Some(&fields!(py, "card_name" => name)),
        )?;
        if parsed.is_none() || !parsed.getattr("target_spec")?.is_none() {
            return Ok(None);
        }
        let recipient = parsed.getattr("recipient")?;
        let kinds = attr(py, damage, "FixedDamageRecipient")?;
        let any = kinds.getattr("ANY_TARGET")?;
        let pw = kinds.getattr("PLAYER_OR_PLANESWALKER")?;
        if (!recipient.is(&any) && !recipient.is(&pw))
            || (truth(&snipped.get_item(1)?)? && !recipient.is(&any))
        {
            return Ok(None);
        }
        let mut effects = vec![
            call(
                py,
                "quorune.life_gain_permission",
                "temporary_life_gain_effect",
                ("any",),
                None,
            )?,
            call(
                py,
                PREVENTION,
                "temporary_damage_prevention_prohibition",
                (),
                None,
            )?,
        ];
        effects.extend(values(&parsed.getattr("effects")?)?);
        let mut mechanics = values(&parsed.getattr("mechanics")?)?;
        mechanics.push(string(py, "cr-119-life"));
        Ok(Some(tuple(
            py,
            &[
                string(py, "damage-turn-life-and-prevention-prohibition-v1"),
                tuple(py, &effects)?,
                parsed.getattr("target_schema")?,
                tuple(py, &mechanics)?,
            ],
        )?))
    }
    #[staticmethod]
    fn enchantment_count_hand_entry_text(text: &str) -> bool {
        text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
            "You may put a land card from your hand onto the battlefield tapped. ",
            "If you control six or more enchantments, instead you may put a creature or land card ",
            "from your hand onto the battlefield tapped."
        ))
    }

    #[staticmethod]
    fn combat_other_artifact_counter_choice_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "At the beginning of combat on your turn, put your choice of a +1/+1 counter ",
            "or two charge counters on up to one other target artifact."
        ))
    }

    #[staticmethod]
    fn white_creature_protection_spell_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Choose a color. White creatures you control gain protection from ",
            "the chosen color until end of turn.",
        ))
    }

    #[staticmethod]
    fn announced_x_control_copy_text(text: &str) -> bool {
        text.replace('’', "'").eq_ignore_ascii_case(concat!(
            "Gain control of target creature with mana value X or less. ",
            "If X is 5 or more, create a token that's a copy of that creature."
        ))
    }

    #[staticmethod]
    fn announced_x_control_copy_branch_count(x: usize) -> usize {
        if x >= 5 { 2 } else { 1 }
    }

    #[staticmethod]
    fn unrestricted_mana_after_graveyard_shuffle(
        selection: &Value<'_>,
        result: &Value<'_>,
    ) -> PyResult<bool> {
        Ok(selection
            .call_method1("get", ("position",))?
            .eq("shuffle")?
            && selection.call_method1("get", ("scope",))?.eq("own")?
            && result.call_method1("get", ("op",))?.eq("mana")?
            && !result.contains("spend_restriction")?)
    }

    #[staticmethod]
    fn fixed_repeatable_modal_budget(
        header: &str,
        printed_modes: usize,
    ) -> Option<(u8, Vec<&'static str>)> {
        let version = match printed_modes {
            3 => 1,
            4 => 2,
            5 => 3,
            _ => return None,
        };
        let (count, ids) = Self::fixed_repeatable_shape(i64::from(version))?;
        let expected = match count {
            3 => "Choose three. You may choose the same mode more than once.",
            5 => "Choose five. You may choose the same mode more than once.",
            _ => return None,
        };
        header
            .eq_ignore_ascii_case(expected)
            .then_some((version, ids))
    }

    #[staticmethod]
    fn fixed_repeatable_shape(version: i64) -> Option<(u8, Vec<&'static str>)> {
        match version {
            1 => Some((3, vec!["mode_1", "mode_2", "mode_3"])),
            2 => Some((3, vec!["mode_1", "mode_2", "mode_3", "mode_4"])),
            3 => Some((5, vec!["mode_1", "mode_2", "mode_3", "mode_4", "mode_5"])),
            _ => None,
        }
    }

    #[staticmethod]
    fn turn_received_damage_watch_template<'py>(
        py: Python<'py>,
        text: &str,
        permanent: &Value<'py>,
    ) -> Optional<'py> {
        if !permanent.is(&PyBool::new(py, false)) {
            return Ok(None);
        }
        let body = concat!(
            r"Choose target creature[.] Whenever that creature is dealt damage this turn, ",
            r"it deals that much damage to each other creature and each player[.]"
        );
        if matches(py, body, &normalize(py, text)?)?.is_none() {
            return Ok(None);
        }
        let owner = "quorune.rules.received_damage_watch";
        let mechanics = [
            "cr-115-targets",
            "cr-120-damage",
            "cr-603-handling-triggered-abilities",
        ];
        Ok(Some(tuple(
            py,
            &[
                attr(py, owner, "WATCHED_DAMAGE_TEMPLATE")?,
                tuple(py, &[call(py, owner, "watched_damage_schedule", (), None)?])?,
                call(py, owner, "watched_damage_target_schema", (), None)?,
                tuple(
                    py,
                    &mechanics
                        .iter()
                        .map(|word| string(py, word))
                        .collect::<Vec<_>>(),
                )?,
            ],
        )?))
    }
    #[staticmethod]
    fn equipped_death_delayed_owner_return_text(text: &str) -> bool {
        text.replace('’', "'").eq_ignore_ascii_case(concat!(
            "Return that card to the battlefield under its owner's control ",
            "at the beginning of the next end step."
        ))
    }

    #[staticmethod]
    fn fixed_damage_source_kind(printed: &str) -> Option<&'static str> {
        match printed.to_ascii_lowercase().as_str() {
            "this artifact" | "this spacecraft" => Some("artifact"),
            "this aura" => Some("aura"),
            "this battle" => Some("battle"),
            "this class" => Some("class"),
            "this creature" => Some("creature"),
            "this enchantment" => Some("enchantment"),
            "this equipment" => Some("equipment"),
            "this land" => Some("land"),
            "this permanent" => Some("permanent"),
            "this planeswalker" => Some("planeswalker"),
            "this spell" => Some("spell"),
            _ => None,
        }
    }
}

#[test]
fn modes_kernel() {
    let header = "Choose five. You may choose the same mode more than once.";
    let (version, ids) = OutcomeTemplates::fixed_repeatable_modal_budget(header, 5).unwrap();
    assert_eq!(version, 3);
    assert_eq!(ids.len(), 5);
    assert!(OutcomeTemplates::fixed_repeatable_modal_budget(header, 4).is_none());
    assert!(OutcomeTemplates::fixed_repeatable_shape(4).is_none());
}
