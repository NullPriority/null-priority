use crate::activation_restriction_text as rules;
use pyo3::prelude::*;

#[pyfunction]
fn compiled_activation_restriction_suffix(normalized: &str) -> Option<(&'static str, String)> {
    rules::attached_restriction(normalized).map(|(kind, condition)| (kind, condition.to_owned()))
}

#[pyfunction]
fn compiled_activation_restriction_prefix(text: &str) -> Option<String> {
    rules::restriction_prefix(text).map(str::to_owned)
}

#[pyfunction(signature = (actual, printed, timing, conditions))]
fn activation_restriction_fully_represented(
    actual: Option<&str>,
    printed: Option<&str>,
    timing: bool,
    conditions: bool,
) -> bool {
    rules::complete_representation(actual, printed, timing, conditions)
}

#[pyfunction]
fn source_sacrifice_damage_and_removal_text(text: &str) -> Option<String> {
    rules::sacrifice_damage_material(text).map(str::to_owned)
}

#[pyfunction]
fn compound_activation_parts(text: &str) -> Option<Vec<String>> {
    let parts = text.split(" and only ").collect::<Vec<_>>();
    ((2..=4).contains(&parts.len()) && !parts.contains(&""))
        .then(|| parts.into_iter().map(str::to_owned).collect())
}

#[pyfunction]
fn read_compound_activation<'py>(
    specs: &Bound<'py, PyAny>,
) -> PyResult<Option<(bool, Py<PyAny>, Vec<Bound<'py, PyAny>>)>> {
    let mut limit = specs.py().None();
    let mut sorcery_speed = false;
    let mut conditions: Vec<Bound<'py, PyAny>> = Vec::new();
    for spec in specs.try_iter()? {
        let spec = spec?;
        if spec.is_none() {
            return Ok(None);
        }
        let next_limit = spec.getattr("activation_limit")?;
        if !next_limit.is_none() {
            if !limit.bind(specs.py()).is_none() {
                return Ok(None);
            }
            limit = next_limit.unbind();
        }
        if spec.getattr("sorcery_speed")?.is_truthy()? {
            if sorcery_speed {
                return Ok(None);
            }
            sorcery_speed = true;
        }
        for condition in spec.getattr("conditions")?.try_iter()? {
            let condition = condition?;
            for previous in &conditions {
                if previous.eq(&condition)? {
                    return Ok(None);
                }
            }
            conditions.push(condition);
        }
    }
    Ok(Some((sorcery_speed, limit, conditions)))
}

#[pyfunction]
fn native_controls_attacking_modified_creature(text: &str) -> bool {
    text.eq_ignore_ascii_case("you control an attacking modified creature")
}

/// The Commander engine has no teammates. Every other active player is an opponent.
#[pyfunction]
fn activation_turn_condition(text: &str) -> Option<&'static str> {
    match text {
        "during your turn" => Some("controllers_turn"),
        "during your upkeep" => Some("controllers_upkeep"),
        "during any upkeep step" => Some("any_upkeep"),
        "if it's not your turn" | "during an opponent's turn" | "during an opponent’s turn" => {
            Some("not_controllers_turn")
        }
        _ => None,
    }
}

/// Normalize only the connector. The direct target grammar still owns the
/// permanent qualifier, canonical counter name and live state predicate.
#[pyfunction]
fn normalized_target_counter_clause(text: &str) -> Option<String> {
    let (subject, counter) = text
        .strip_suffix(" counter on it")?
        .split_once(" that has ")?;
    if subject.is_empty() || !(counter.starts_with("a ") || counter.starts_with("an ")) {
        return None;
    }
    Some(format!("{subject} with {counter} counter on it"))
}

#[pyfunction]
fn activation_discard_supertype(clause: &str) -> Option<&'static str> {
    match clause.to_ascii_lowercase().as_str() {
        "discard a legendary card" => Some("legendary"),
        "discard a snow card" => Some("snow"),
        "discard a basic card" => Some("basic"),
        _ => None,
    }
}

#[pyfunction]
fn activation_upkeep_permitted(condition: &str, phase: &str, step: &str, own_turn: bool) -> bool {
    phase == "beginning"
        && step == "upkeep"
        && (condition == "any_upkeep" || (condition == "controllers_upkeep" && own_turn))
}

/// Reuse the public history grammar; unknown event qualifiers remain unresolved.
#[pyfunction]
fn activation_history_material(text: &str) -> String {
    let suffix = text
        .strip_prefix("you've ")
        .or_else(|| text.strip_prefix("you’ve "))
        .or_else(|| text.strip_prefix("you have "));
    match suffix {
        Some(event)
            if matches!(
                event,
                "discarded a card this turn" | "sacrificed an artifact this turn"
            ) =>
        {
            format!("you {event}")
        }
        _ => text.to_owned(),
    }
}

#[pyfunction]
fn direct_creature_state(phrase: &str) -> Option<&'static str> {
    match phrase {
        "target attacking equipped creature" => Some("attacking_equipped"),
        "target face-down creature" => Some("face_down"),
        _ => None,
    }
}

#[pyfunction]
fn controller_top_exile_price(text: &str) -> Option<(bool, u8, u8)> {
    match text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase()
        .as_str()
    {
        "{t}, pay 1 life" => Some((true, 1, 0)),
        "{3}" if text == "{3}" => Some((false, 0, 3)),
        _ => None,
    }
}

#[pyfunction]
fn activation_graveyard_subtype(clause: &str) -> Option<String> {
    let text = clause.to_ascii_lowercase();
    let body = text
        .strip_prefix("exile ")?
        .strip_suffix(" card from your graveyard")?;
    activation_card_subtype(body)
}

#[pyfunction]
fn activation_discard_subtype(clause: &str) -> Option<String> {
    let text = clause.to_ascii_lowercase();
    activation_card_subtype(text.strip_prefix("discard ")?.strip_suffix(" card")?)
}

fn activation_card_subtype(body: &str) -> Option<String> {
    let (article, subtype) = body.split_once(' ')?;
    let vowel = matches!(
        *subtype.as_bytes().first()?,
        b'a' | b'e' | b'i' | b'o' | b'u'
    );
    (article == if vowel { "an" } else { "a" }).then(|| subtype.to_owned())
}

/// A single setting never overwrites the opposite characteristic in layer 7b.
#[pyfunction]
fn single_base_power_subject(body: &str) -> Option<&'static str> {
    match body.to_ascii_lowercase().as_str() {
        "target attacking creature has base power 0" => Some("target attacking creature"),
        "target creature with flying has base power 0" => Some("target creature with flying"),
        _ => None,
    }
}

#[pyfunction]
fn source_excluded_base_subject(subject: &str) -> bool {
    subject.eq_ignore_ascii_case("target creature other than this creature")
}

/// Non-expiring, retaining forms. Reject appended abilities and temporary riders.
#[pyfunction]
fn retaining_colored_land_form(text: &str) -> Option<&'static str> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase()
        .replace('’', "'");
    match normalized.as_str() {
        "target land becomes a 2/2 green creature that's still a land."
        | "target land becomes a 2/2 green creature that's still a land. (this effect lasts indefinitely.)" => {
            Some("green_land")
        }
        "target snow land becomes a 2/2 blue elemental creature with flying. it's still a land." => {
            Some("blue_snow_land")
        }
        "target forest becomes a 4/4 black and green elemental horror creature. it's still a land." => {
            Some("black_green_forest")
        }
        _ => None,
    }
}

#[pyfunction]
fn paid_sacrifice_search_clause(text: &str, card_type: &str, pronoun: &str, shared: bool) -> bool {
    let text = text.to_ascii_lowercase().replace('’', "'");
    if shared {
        return card_type == "creature"
            && pronoun == "that card"
            && text
                == concat!(
                    "search your library for a creature card that shares a creature type with the sacrificed ",
                    "creature and has mana value equal to 1 plus that creature's mana value. ",
                    "put that card onto the battlefield, then shuffle."
                );
    }
    let article = match (card_type, pronoun) {
        ("artifact", "it" | "that card") => "an",
        ("creature", "that card") => "a",
        _ => return false,
    };
    text == format!(
        "search your library for {article} {card_type} card with mana value equal to 1 plus the sacrificed {card_type}'s mana value, put {pronoun} onto the battlefield, then shuffle."
    )
}

/// Conjunction of two adjacent, distinct canonical creature subtypes.
#[pyfunction]
fn required_search_subtypes(quality: &str) -> Option<(&str, &str)> {
    let (first, second) = quality.split_once(' ')?;
    (first != second
        && [first, second]
            .iter()
            .all(|word| !word.is_empty() && word.bytes().all(|b| b.is_ascii_lowercase())))
    .then_some((first, second))
}

#[pyfunction]
fn counted_land_animation_form(text: &str) -> Option<&'static str> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase()
        .replace('’', "'");
    match normalized.as_str() {
        "target land you control becomes an x/x elemental creature with trample and haste until end of turn, where x is the number of enchantments you control. it's still a land." => {
            Some("enchantments")
        }
        "until end of turn, target land you control becomes an x/x citizen creature with haste in addition to its other types, where x is twice the number of gates you control." => {
            Some("gates")
        }
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(counted_land_animation_form, module)?)?;
    module.add_function(wrap_pyfunction!(required_search_subtypes, module)?)?;
    module.add_function(wrap_pyfunction!(paid_sacrifice_search_clause, module)?)?;
    module.add_function(wrap_pyfunction!(retaining_colored_land_form, module)?)?;
    module.add_function(wrap_pyfunction!(single_base_power_subject, module)?)?;
    module.add_function(wrap_pyfunction!(source_excluded_base_subject, module)?)?;
    module.add_function(wrap_pyfunction!(activation_graveyard_subtype, module)?)?;
    module.add_function(wrap_pyfunction!(activation_discard_subtype, module)?)?;
    module.add_function(wrap_pyfunction!(controller_top_exile_price, module)?)?;
    module.add_function(wrap_pyfunction!(direct_creature_state, module)?)?;
    module.add_function(wrap_pyfunction!(activation_history_material, module)?)?;
    module.add_function(wrap_pyfunction!(activation_upkeep_permitted, module)?)?;
    module.add_function(wrap_pyfunction!(activation_discard_supertype, module)?)?;
    module.add_function(wrap_pyfunction!(activation_turn_condition, module)?)?;
    module.add_function(wrap_pyfunction!(normalized_target_counter_clause, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_controls_attacking_modified_creature,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        compiled_activation_restriction_suffix,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        compiled_activation_restriction_prefix,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        activation_restriction_fully_represented,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_sacrifice_damage_and_removal_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(compound_activation_parts, module)?)?;
    module.add_function(wrap_pyfunction!(read_compound_activation, module)?)?;
    Ok(())
}
