//! Compile complete public graveyard return programs through existing typed owners.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString};

use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, fields, optional, string, tuple, values,
};

const RULES: &str = "quorune.rules.graveyard_return_choices";
const SEQUENCE: &str = "quorune.compiler.fixed_effect_clause_sequences";
const MILL: &str = "quorune.compiler.mill_templates";
const GRAMMAR: &str = "quorune.compiler.regex_working_set";

fn full<'py>(py: Python<'py>, pattern: &str, text: &str) -> Optional<'py> {
    Ok(optional(call(
        py,
        GRAMMAR,
        "fullmatch",
        (pattern, text, attr(py, GRAMMAR, "I")?),
        None,
    )?))
}

fn normalize(value: &Value<'_>, apostrophe: bool) -> PyResult<String> {
    let mut value = value.call_method0("casefold")?;
    if apostrophe {
        value = value.call_method1("replace", ("’", "'"))?;
    }
    let parts: Vec<String> = value.call_method0("split")?.extract()?;
    Ok(parts.join(" "))
}

fn subtype<'py>(value: &Value<'py>) -> Optional<'py> {
    Ok(optional(call(
        value.py(),
        "quorune.creature_subtypes",
        "canonical_creature_subtype",
        (value,),
        None,
    )?))
}

fn selection<'py>(
    py: Python<'py>,
    name: &str,
    types: Value<'py>,
    params: Option<&Bound<'py, PyDict>>,
) -> PyResult<Value<'py>> {
    let selection = call(py, RULES, "GraveyardReturnSelection", (types,), params)?;
    let effect = fields!(py, "op" => attr(py, RULES, "OPERATION")?, "player" => "$controller",
                        "selection" => selection.call_method0("to_dict")?);
    compiled(
        py,
        name,
        &[effect.into_any()],
        &[attr(py, RULES, "MECHANIC")?],
    )
}

fn compiled<'py>(
    py: Python<'py>,
    name: &str,
    effects: &[Value<'py>],
    mechanics: &[Value<'py>],
) -> PyResult<Value<'py>> {
    tuple(
        py,
        &[
            string(py, name),
            tuple(py, effects)?,
            py.None().into_bound(py),
            tuple(py, mechanics)?,
        ],
    )
}

fn named_return<'py>(py: Python<'py>, name: &str, builder: &str) -> PyResult<Value<'py>> {
    compiled(
        py,
        name,
        &[call(py, RULES, builder, (), None)?],
        &[attr(py, RULES, "MECHANIC")?],
    )
}

fn type_terms<'py>(py: Python<'py>, names: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &names
            .iter()
            .map(|name| string(py, name))
            .collect::<Vec<_>>(),
    )
}

fn sequence_template<'py>(
    py: Python<'py>,
    first: &Value<'py>,
    second: &Value<'py>,
) -> PyResult<Value<'py>> {
    let mut effects = values(&first.get_item(1)?)?;
    effects.extend(values(&second.get_item(1)?)?);
    let mut mechanics = vec![attr(py, SEQUENCE, "FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC")?];
    mechanics.extend(values(&first.get_item(3)?)?);
    mechanics.extend(values(&second.get_item(3)?)?);
    let fields = fields!(py,
        "component_template_ids" => (first.get_item(0)?, second.get_item(0)?),
        "_effects" => tuple(py, &effects)?, "_target_schema" => py.None(),
        "mechanic_ids" => tuple(py, &mechanics)?);
    call(
        py,
        SEQUENCE,
        "FixedEffectClauseSequenceTemplate",
        (),
        Some(&fields),
    )?
    .call_method0("compiled")
}

fn event_body_matches(
    binding: &Value<'_>,
    body: &Value<'_>,
    event: &str,
    variant: &str,
) -> PyResult<bool> {
    Ok(binding.getattr("event")?.getattr("value")?.eq(event)?
        && binding.getattr("variant")?.eq(variant)?
        && binding.getattr("active_zone")?.eq("battlefield")?
        && body.eq(binding.getattr("body")?)?)
}

fn read_single<'py>(py: Python<'py>, trimmed: &str) -> Optional<'py> {
    if let Some(matched) = full(
        py,
        r"You may return (?:a|one) (?P<subject>creature or land|creature|land|permanent) card from your graveyard to your hand\.?",
        trimmed,
    )? {
        let subject: String = matched
            .get_item("subject")?
            .call_method0("casefold")?
            .extract()?;
        let types = if subject == "creature or land" {
            type_terms(py, &["creature", "land"])?
        } else {
            call(
                py,
                "quorune.rules.graveyard_card_targets",
                "GraveyardCardTargetKind",
                (subject + " card",),
                None,
            )?
            .getattr("types_any")?
        };
        return Ok(Some(selection(
            py,
            "own-graveyard-return-choice-v1",
            types,
            None,
        )?));
    }
    if let Some(matched) = full(
        py,
        r"You may return a non-(?P<subtype>.+?) creature card or a planeswalker card from your graveyard to your hand\.?",
        trimmed,
    )? {
        if let Some(subtype) = subtype(&matched.get_item("subtype")?)? {
            let params = fields!(py, "schema_version" => 3, "excluded_creature_subtype" => subtype);
            return Ok(Some(selection(
                py,
                "own-graveyard-subtype-qualified-return-v3",
                type_terms(py, &["creature", "planeswalker"])?,
                Some(&params),
            )?));
        }
    }
    read_bounded(py, trimmed, false)
}

fn read_bounded<'py>(py: Python<'py>, text: &str, combined: bool) -> Optional<'py> {
    let (pattern, version, name, field) = if combined {
        (
            r"Return up to two creature cards with total mana value (?P<maximum>0|[1-9][0-9]?) or less from your graveyard to the battlefield\.?",
            "COMBINED_MANA_VALUE_RETURN_VERSION",
            "own-graveyard-combined-mana-value-return-v8",
            "total_mana_value_max",
        )
    } else {
        (
            r"You may return (?:a|one) creature card with mana value (?P<maximum>0|[1-9][0-9]?) or less from your graveyard to the battlefield\.?",
            "BOUNDED_BATTLEFIELD_RETURN_VERSION",
            "own-graveyard-bounded-battlefield-return-v4",
            "mana_value_max",
        )
    };
    let Some(matched) = full(py, pattern, text)? else {
        return Ok(None);
    };
    let maximum: String = matched.get_item("maximum")?.extract()?;
    let Ok(maximum) = maximum.parse::<u8>() else {
        return Ok(None);
    };
    if maximum > 20 {
        return Ok(None);
    }
    let parameters = fields!(py, "schema_version" => attr(py, RULES, version)?);
    parameters.set_item(field, maximum)?;
    Ok(Some(selection(
        py,
        name,
        type_terms(py, &["creature"])?,
        Some(&parameters),
    )?))
}

fn mill_template<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    Ok(optional(call(
        py,
        MILL,
        "fixed_mill_effect_template",
        (text,),
        None,
    )?))
}

fn all_graveyards_after_mill<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    const EACH: &str = concat!(
        r"(?P<mill>Each player mills [^.]+)\. For each player, choose a creature or planeswalker card in that player's graveyard\. ",
        r"Put those cards onto the battlefield under your control\. Then each creature you control becomes an? ",
        r"(?P<subtype>.+?) in addition to its other types\."
    );
    const SINGLE: &str = concat!(
        r"(?P<mill>Each player mills [^.]+)\. ",
        r"(?:Then (?:you )?)?put (?:a|one) creature card from a graveyard onto the battlefield under your control\."
    );
    let (matched, each) = if let Some(matched) = full(py, EACH, text)? {
        (matched, true)
    } else if let Some(matched) = full(py, SINGLE, text)? {
        (matched, false)
    } else {
        return Ok(None);
    };
    let mill_text: String = matched
        .get_item("mill")?
        .call_method0("capitalize")?
        .extract()?;
    let Some(mill) = mill_template(py, &(mill_text + "."))? else {
        return Ok(None);
    };
    let mill = mill.call_method0("compiled")?;
    if !mill.get_item(2)?.is_none() {
        return Ok(None);
    }
    let mut effects = values(&mill.get_item(1)?)?;
    let mut mechanics = values(&mill.get_item(3)?)?;
    let name = if each {
        let Some(subtype) = subtype(&matched.get_item("subtype")?)? else {
            return Ok(None);
        };
        effects.push(call(py, RULES, "each_graveyard_return_effect", (), None)?);
        effects.push(call(
            py,
            "quorune.zone_object_subtype_grants",
            "locked_creature_subtype_effect",
            (subtype,),
            None,
        )?);
        "each-graveyard-return-after-mill-v1"
    } else {
        effects.push(call(py, RULES, "single_graveyard_return_effect", (), None)?);
        "one-creature-any-graveyard-return-after-mill-v2"
    };
    mechanics.push(attr(py, RULES, "EACH_GRAVEYARD_RETURN_MECHANIC")?);
    Ok(Some(compiled(py, name, &effects, &mechanics)?))
}

#[pyclass]
pub(crate) struct GraveyardReturnChoiceCompiler;

#[pymethods]
impl GraveyardReturnChoiceCompiler {
    #[staticmethod]
    fn same_turn_graveyard_target_profile(text: &str) -> Option<&'static str> {
        let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
        if normalized.eq_ignore_ascii_case(concat!(
            "Choose up to two target permanent cards in your graveyard that were put there ",
            "from the battlefield this turn. Return them to the battlefield tapped."
        )) {
            Some("permanent_tapped")
        } else if normalized.eq_ignore_ascii_case(concat!(
            "Choose up to four target creature cards in your graveyard that were put there ",
            "from the battlefield this turn. Return them to the battlefield."
        )) {
            Some("creature")
        } else {
            None
        }
    }

    #[staticmethod]
    fn is_bounded_other_creature_death_return_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Return another target creature card with mana value 3 or less ",
            "from your graveyard to the battlefield."
        ))
    }

    #[staticmethod]
    fn is_optional_death_exile_owned_return_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(
            "you may exile it. If you do, return target card from your graveyard to your hand.",
        )
    }

    #[staticmethod]
    fn opponent_death_exile_counter_subtype(text: &str) -> Option<&str> {
        const PREFIX: &str = "Exile it and put a +1/+1 counter on each ";
        const SUFFIX: &str = " you control.";
        let end = text.len().checked_sub(SUFFIX.len())?;
        let subtype = text.get(PREFIX.len()..end)?;
        (text.get(..PREFIX.len())?.eq_ignore_ascii_case(PREFIX)
            && text.get(end..)?.eq_ignore_ascii_case(SUFFIX)
            && !subtype.is_empty()
            && !subtype.contains('\n'))
        .then_some(subtype)
    }

    #[staticmethod]
    fn random_creature_branch_text(text: &str) -> bool {
        let material = text
            .replace('’', "'")
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ");
        material.eq_ignore_ascii_case(concat!(
            "Choose a card at random in your graveyard. If it's a creature card, ",
            "put it onto the battlefield. Otherwise, put it into your hand.",
        ))
    }

    #[staticmethod]
    fn selected_player_graveyards_exile_and_draw_text(text: &str) -> bool {
        text.eq_ignore_ascii_case("Exile any number of target players' graveyards. Draw a card.")
            || text.eq_ignore_ascii_case(
                "Exile any number of target players’ graveyards. Draw a card.",
            )
    }

    #[staticmethod]
    fn gift_owned_permanent_hand_return_text(text: &str) -> bool {
        text == concat!(
            "return target permanent card from your graveyard to your hand. ",
            "if the gift was promised, instead return two target permanent cards from your graveyard to your hand."
        )
    }

    #[staticmethod]
    fn qualified_creature_subtype_pair(
        py: Python<'_>,
        text: &str,
    ) -> PyResult<Option<Vec<String>>> {
        let Some(matched) = full(
            py,
            r"(?P<left>[A-Za-z][A-Za-z'’-]*) or (?P<right>[A-Za-z][A-Za-z'’-]*) creature",
            text,
        )?
        else {
            return Ok(None);
        };
        let Some(left) = subtype(&matched.get_item("left")?)? else {
            return Ok(None);
        };
        let Some(right) = subtype(&matched.get_item("right")?)? else {
            return Ok(None);
        };
        let mut terms = vec![left.extract::<String>()?, right.extract::<String>()?];
        if terms[0] == terms[1] {
            return Ok(None);
        }
        terms.sort_unstable();
        Ok(Some(terms))
    }

    #[staticmethod]
    fn combat_surveil_land_return_template<'py>(
        binding: &Value<'py>,
        body: &Value<'py>,
    ) -> Optional<'py> {
        let py = body.py();
        if !event_body_matches(
            binding,
            body,
            "damage.dealt",
            "source_combat_damage_player_or_battle",
        )? || normalize(body, false)?
            != "surveil 1, then you may return a land card from your graveyard to the battlefield tapped."
        {
            return Ok(None);
        }
        let first = call(
            py,
            "quorune.compiler.surveil_templates",
            "FixedSurveilEffectTemplate",
            (1,),
            None,
        )?
        .call_method0("compiled")?;
        let second = named_return(
            py,
            "untargeted-tapped-land-graveyard-return-v6",
            "optional_tapped_land_return_effect",
        )?;
        Ok(Some(sequence_template(py, &first, &second)?))
    }

    #[staticmethod]
    fn graveyard_return_choice_template<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        let raw = PyString::new(py, text).into_any();
        let normalized = normalize(&raw, true)?;
        if let Some(result) = all_graveyards_after_mill(py, &normalized)? {
            return Ok(Some(result));
        }
        if normalized
            == concat!(
                "return target card from your graveyard to your hand, then choose an opponent. ",
                "that player returns a card from their graveyard to their hand."
            )
        {
            return Ok(Some(call(
                py,
                "quorune.rules.opponent_graveyard_return",
                "compiled_return_sequence",
                (),
                None,
            )?));
        }
        if normalized
            == concat!(
                "choose a creature card in an opponent's graveyard, then that player chooses a creature card in your graveyard. ",
                "you may return those cards to the battlefield under their owners' control."
            )
        {
            return Ok(Some(named_return(
                py,
                "paired-public-graveyard-return-v1",
                "paired_graveyard_return_effect",
            )?));
        }
        if normalized
            == "return any number of permanent cards with different names from your graveyard to the battlefield."
        {
            return Ok(Some(named_return(
                py,
                "own-graveyard-different-name-permanent-return-v1",
                "different_name_permanent_return_effect",
            )?));
        }
        if normalize(&raw, false)?
            == concat!(
                "return to your hand the creature card in your graveyard with the greatest power. ",
                "if two or more cards are tied for greatest power, you choose one of them."
            )
        {
            let params = fields!(py, "schema_version" => 2);
            return Ok(Some(selection(
                py,
                "own-graveyard-greatest-power-return-v2",
                type_terms(py, &["creature"])?,
                Some(&params),
            )?));
        }
        let trimmed: String = raw.call_method0("strip")?.extract()?;
        if let Some(result) = read_single(py, &trimmed)? {
            return Ok(Some(result));
        }
        if let Some(result) = read_bounded(py, &trimmed, true)? {
            return Ok(Some(result));
        }
        let Some(matched) = full(
            py,
            r"(?P<mill>Mill .+? cards?)(?:, then|\. Then) (?P<returned>(?:You may )?return .+)",
            &trimmed,
        )?
        else {
            return Ok(None);
        };
        let mill_text: String = matched.get_item("mill")?.extract()?;
        let returned: String = matched
            .get_item("returned")?
            .call_method0("strip")?
            .extract()?;
        let Some(mill) = mill_template(py, &(mill_text + "."))? else {
            return Ok(None);
        };
        if !mill.getattr("target_schema")?.is_none() {
            return Ok(None);
        }
        let returned = if let Some(result) = read_single(py, &returned)? {
            result
        } else if normalized
            == concat!(
                "mill three cards, then return any number of artifact creature cards ",
                "with total mana value 6 or less from your graveyard to the battlefield."
            )
        {
            // The intersection belongs to the versioned query, never a types_any union.
            let params = fields!(py,
                "schema_version" => attr(py, RULES, "ARTIFACT_CREATURE_RETURN_VERSION")?,
                "total_mana_value_max" => 6);
            selection(
                py,
                "own-graveyard-artifact-creature-total-mana-value-v13",
                type_terms(py, &[])?,
                Some(&params),
            )?
        } else if let Some(branch) = full(
            py,
            concat!(
                r"return a land card or (?P<kind>[^,.()]+) card from your graveyard to your hand\. ",
                r"If you can['’]t, draw a card\.",
                r"(?: \(To mill a card, put the top card of your library into your graveyard\.\))?"
            ),
            &returned,
        )? {
            let Some(kind) = subtype(&branch.get_item("kind")?)? else {
                return Ok(None);
            };
            let params = fields!(py, "schema_version" => attr(py, RULES, "LAND_OR_SUBTYPE_DRAW_VERSION")?,
                                 "alternate_subtype" => kind);
            selection(
                py,
                "own-graveyard-land-or-subtype-else-draw-v12",
                type_terms(py, &["land"])?,
                Some(&params),
            )?
        } else if returned
            .eq_ignore_ascii_case("Return a creature card from your graveyard to the battlefield.")
        {
            selection(
                py,
                "own-graveyard-mandatory-creature-battlefield-v11",
                type_terms(py, &["creature"])?,
                Some(&fields!(py, "schema_version" =>
                    attr(py, RULES, "MANDATORY_CREATURE_BATTLEFIELD_RETURN_VERSION")?)),
            )?
        } else if full(
            py,
            r"Return a creature or planeswalker card from your graveyard to your hand\.?",
            &returned,
        )?
        .is_some()
        {
            named_return(
                py,
                "own-graveyard-mandatory-creature-planeswalker-v5",
                "mandatory_creature_or_planeswalker_return_effect",
            )?
        } else {
            return Ok(None);
        };
        Ok(Some(sequence_template(
            py,
            &mill.call_method0("compiled")?,
            &returned,
        )?))
    }

    #[staticmethod]
    fn defending_nonland_return_template<'py>(
        binding: &Value<'py>,
        body: &Value<'py>,
    ) -> Optional<'py> {
        if !event_body_matches(binding, body, "creature.attacks", "source_attacks")?
            || normalize(body, false)?
                != concat!(
                    "defending player chooses a nonland card in your graveyard. return that card to your hand. ",
                    "this creature gets +x/+0 until end of turn, where x is the mana value of that card."
                )
        {
            return Ok(None);
        }
        Ok(Some(named_return(
            body.py(),
            "defending-nonland-graveyard-growth-v1",
            "defending_nonland_return_effect",
        )?))
    }
}
