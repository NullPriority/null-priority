use crate::source_attack_power_stats as rules;
use pyo3::prelude::*;
use pyo3::types::{PyInt, PyMapping};
use std::collections::BTreeSet;

#[pyfunction]
fn native_opponents_lose_life_per_direct_attacker(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "each opponent loses life equal to the number of creatures attacking them.",
    )
}

#[pyfunction]
fn native_controller_attack_batch_binding(text: &str) -> Option<(Option<u8>, String)> {
    let (head, body) = text.split_once(", ")?;
    if body.is_empty() || body.contains('\n') {
        return None;
    }
    let minimum = match head.to_ascii_lowercase().as_str() {
        "whenever you attack" => None,
        "whenever you attack with two or more creatures" => Some(2),
        "whenever you attack with three or more creatures"
        | "when you attack with three or more creatures" => Some(3),
        _ => return None,
    };
    Some((minimum, body.to_owned()))
}

#[pyfunction]
fn parse_source_attack_power_stats(text: &str) -> Option<(String, String, u16, i64, i64)> {
    rules::source_attack_power_stat_clause(text).map(|parsed| {
        (
            parsed.source.to_owned(),
            parsed.result_source.to_owned(),
            parsed.threshold,
            parsed.power,
            parsed.toughness,
        )
    })
}

#[pyfunction]
fn source_attack_power_program_scope(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    let coverage = program.getattr("coverage")?;
    Ok(program.getattr("event")?.eq("creature.attacks")?
        && program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("target_schema")?.is_none()
        && program.getattr("cost_schema")?.is_none()
        && !program.getattr("handlers")?.is_truthy()?
        && program.getattr("trigger_limit")?.is_none()
        && !coverage.contains("intervening_condition")?
        && !coverage.contains("one_or_more_event_batch")?
        && !program.getattr("requires_arbiter")?.is_truthy()?)
}

#[pyfunction]
fn source_attack_power_stat_is_closed(effects: &Bound<'_, PyAny>) -> PyResult<bool> {
    if effects.len()? != 1 {
        return Ok(false);
    }
    let effect = effects.get_item(0)?;
    let Ok(mapping) = effect.cast::<PyMapping>() else {
        return Ok(false);
    };
    let keys = mapping
        .keys()?
        .extract::<Vec<String>>()?
        .into_iter()
        .collect::<BTreeSet<_>>();
    let mut expected = ["op", "card", "power", "toughness"]
        .into_iter()
        .map(str::to_owned)
        .collect::<BTreeSet<_>>();
    if !expected.is_subset(&keys) || !effect.get_item("card")?.eq("$source.zone_object")? {
        return Ok(false);
    }
    let op = effect.get_item("op")?;
    if op.eq("apply_source_characteristics_until_end_of_turn")? {
        let unchanged = [
            "set_card_types",
            "set_subtypes",
            "set_colors",
            "base_power",
            "base_toughness",
        ];
        expected.extend(unchanged.into_iter().map(str::to_owned));
        expected.insert("keywords".to_owned());
        if keys != expected {
            return Ok(false);
        }
        for field in unchanged {
            if !effect.get_item(field)?.is_none() {
                return Ok(false);
            }
        }
        let Ok(keywords) = effect.get_item("keywords")?.extract::<Vec<String>>() else {
            return Ok(false);
        };
        if keywords != ["Menace"] {
            return Ok(false);
        }
    } else if keys != expected || !op.eq("modify_stats_until_end_of_turn")? {
        return Ok(false);
    }
    let power = effect.get_item("power")?;
    let toughness = effect.get_item("toughness")?;
    Ok(power.is_exact_instance_of::<PyInt>()
        && toughness.is_exact_instance_of::<PyInt>()
        && (!power.eq(0)? || !toughness.eq(0)?))
}

#[pyfunction]
fn native_self_or_enchanted_attack_loss(text: &str) -> bool {
    text.trim().eq_ignore_ascii_case(
        "Whenever this creature or enchanted creature attacks, defending player loses 2 life.",
    )
}

#[pyfunction]
fn native_enlist_scry_count(text: &str) -> Option<u8> {
    let normalized = text.trim().to_ascii_lowercase();
    let digits = normalized
        .strip_prefix("whenever this creature enlists a creature, scry ")?
        .strip_suffix('.')?;
    match digits {
        "1" | "2" | "3" => digits.parse().ok(),
        _ => None,
    }
}

#[pyfunction]
fn native_defender_attack_draw(text: &str) -> bool {
    text.trim().eq_ignore_ascii_case(concat!(
        "Whenever an opponent attacks, if they attacked you and/or a planeswalker you control, ",
        "draw a card."
    ))
}

#[pyfunction]
fn native_coattacker_draw_subject(text: &str) -> Option<&str> {
    const PREFIX: &str = "whenever ";
    const SUFFIX: &str = " and at least one other creature attack, draw a card.";
    let normalized = text.to_ascii_lowercase();
    if !normalized.starts_with(PREFIX) || !normalized.ends_with(SUFFIX) {
        return None;
    }
    let subject = text.get(PREFIX.len()..text.len() - SUFFIX.len())?;
    (!subject.is_empty() && subject.trim() == subject).then_some(subject)
}

#[pyfunction]
fn native_has_declared_coattacker(
    rows: Vec<(String, String, String)>,
    reference: &str,
    incarnation: &str,
    controller: &str,
) -> bool {
    rows.iter().any(|(member, identity, seat)| {
        member == reference && identity == incarnation && seat == controller
    }) && rows
        .iter()
        .any(|(_, identity, seat)| identity != incarnation && seat == controller)
}

#[pyfunction]
fn legendary_coattacker_draw_subject(text: &str) -> Option<&str> {
    const PREFIX: &str = "Whenever you attack with ";
    const SUFFIX: &str = " and another legendary creature, draw a card.";
    let normalized = text.to_ascii_lowercase();
    if !normalized.starts_with(&PREFIX.to_ascii_lowercase())
        || !normalized.ends_with(&SUFFIX.to_ascii_lowercase())
    {
        return None;
    }
    let subject = text.get(PREFIX.len()..text.len() - SUFFIX.len())?;
    (!subject.is_empty() && subject.trim() == subject).then_some(subject)
}

#[pyfunction]
fn has_sealed_legendary_coattacker(
    rows: Vec<(String, String, Vec<String>)>,
    source_incarnation: &str,
    controller: &str,
) -> bool {
    rows.iter()
        .any(|(incarnation, owner, _)| incarnation == source_incarnation && owner == controller)
        && rows.iter().any(|(incarnation, owner, supertypes)| {
            incarnation != source_incarnation
                && owner == controller
                && supertypes.iter().any(|supertype| supertype == "legendary")
        })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_self_or_enchanted_attack_loss,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_enlist_scry_count, module)?)?;
    module.add_function(wrap_pyfunction!(native_defender_attack_draw, module)?)?;
    module.add_function(wrap_pyfunction!(native_coattacker_draw_subject, module)?)?;
    module.add_function(wrap_pyfunction!(native_has_declared_coattacker, module)?)?;
    module.add_function(wrap_pyfunction!(legendary_coattacker_draw_subject, module)?)?;
    module.add_function(wrap_pyfunction!(has_sealed_legendary_coattacker, module)?)?;
    module.add_function(wrap_pyfunction!(parse_source_attack_power_stats, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_controller_attack_batch_binding,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_opponents_lose_life_per_direct_attacker,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(source_attack_power_program_scope, module)?)?;
    module.add_function(wrap_pyfunction!(
        source_attack_power_stat_is_closed,
        module
    )?)?;
    Ok(())
}
