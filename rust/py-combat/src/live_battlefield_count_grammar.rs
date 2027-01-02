//! Closed live battlefield count grammar, independent from fixed query assembly.

use pyo3::prelude::*;
use pyo3::types::PyInt;

type Object<'py> = Bound<'py, PyAny>;
const NUMERIC: &str = r"(?P<other>other )?creatures? you control with (?P<stat>power|toughness) (?P<value>[0-9]+) or (?P<bound>greater|less)";
const COLOR: &str = r"(?P<color>white|blue|black|red|green) creatures? your opponents control";

fn matched<'py>(regex: &Object<'py>, pattern: &str, input: &str) -> PyResult<Object<'py>> {
    regex.call_method1("fullmatch", (pattern, input, regex.getattr("I")?))
}

#[pyfunction]
fn native_live_battlefield_quantity_text(
    value: &str,
    complete: bool,
    regex: &Object<'_>,
) -> PyResult<Option<String>> {
    let text = value.trim().trim_end_matches('.');
    if complete {
        let capture = matched(regex, r"(?:the )?number of (?P<objects>.+)", text)?;
        if capture.is_none() {
            return Ok(None);
        }
        return Ok(Some(capture.get_item("objects")?.extract()?));
    }
    Ok(Some(text.to_owned()))
}

#[pyfunction]
fn native_live_battlefield_quantity_alias(
    text: &str,
    regex: &Object<'_>,
) -> PyResult<Option<&'static str>> {
    let normalized = text.to_lowercase();
    let mode = match normalized.as_str() {
        "opponent who controls fewer creatures than you" => "fewer-creatures",
        "permanents you own that your opponents control" => "owned-opponent",
        "nontoken permanent you control that entered this turn"
        | "nontoken permanents you control that entered this turn" => {
            "controlled-nontoken-entrants"
        }
        "unlocked doors among rooms you control" => "unlocked-doors",
        "modified creatures you control other than this creature" => "other-modified",
        "tapped artifacts and/or creatures you control" => "tapped-artifact-or-creature",
        "tapped creature your opponents control" | "tapped creatures your opponents control" => {
            "tapped-opponent-creature"
        }
        "creature" | "creatures" | "artifact" | "artifacts" | "land" | "lands" | "permanent"
        | "permanents" => "bare",
        _ if !matched(regex, r"creatures? attacking you", text)?.is_none() => {
            "attacking-controller"
        }
        _ => return Ok(None),
    };
    Ok(Some(mode))
}

#[pyfunction]
fn native_live_numeric_creature_quantity<'py>(
    text: &str,
    regex: &Object<'py>,
) -> PyResult<Option<(String, bool, Object<'py>, bool)>> {
    let candidate = matched(regex, NUMERIC, text)?;
    if candidate.is_none() {
        return Ok(None);
    }
    let statistic = candidate
        .get_item("stat")?
        .extract::<String>()?
        .to_ascii_lowercase();
    let at_least = candidate
        .get_item("bound")?
        .extract::<String>()?
        .eq_ignore_ascii_case("greater");
    let value = regex
        .py()
        .get_type::<PyInt>()
        .call1((candidate.get_item("value")?,))?;
    let other = candidate.get_item("other")?.is_truthy()?;
    Ok(Some((statistic, at_least, value, other)))
}

#[pyfunction]
fn native_live_opponent_creature_color(text: &str, regex: &Object<'_>) -> PyResult<Option<String>> {
    let candidate = matched(regex, COLOR, text)?;
    if candidate.is_none() {
        return Ok(None);
    }
    Ok(Some(candidate.get_item("color")?.extract()?))
}

#[pyfunction]
fn native_attack_treasure_damage_result(body: &str) -> Option<&'static str> {
    const RESULT: &str = "deals damage equal to the number of treasures you control to any target.";
    let (source, result) = body.split_once(' ')?;
    if (source.eq_ignore_ascii_case("he") || source.eq_ignore_ascii_case("she"))
        && result.eq_ignore_ascii_case(RESULT)
    {
        return Some("It deals damage equal to the number of Treasures you control to any target.");
    }
    None
}

#[pyfunction]
fn native_half_controlled_subtype_count_subject(
    text: &str,
    regex: &Object<'_>,
) -> PyResult<Option<String>> {
    let candidate = matched(
        regex,
        r"half the number of (?P<subject>[a-z]+ you control), rounded down\.?",
        text.trim(),
    )?;
    if candidate.is_none() {
        return Ok(None);
    }
    Ok(Some(candidate.get_item("subject")?.extract()?))
}

#[pyfunction]
fn half_battlefield_count_rounded_down(count: u64) -> u64 {
    count / 2
}

#[pyfunction]
fn is_battlefield_source_additional_land_text(text: &str) -> bool {
    text.trim().replace('’', "'").eq_ignore_ascii_case(
        "As long as this creature is on the battlefield, it's a land in addition to its other types.",
    )
}

#[pyfunction]
fn source_flying_knight_setting_type_first(text: &str) -> Option<&'static str> {
    text.trim()
        .trim_end_matches('.')
        .eq_ignore_ascii_case(
            "This permanent has flying and is a Knight in addition to its other types",
        )
        .then_some("This permanent is a Knight in addition to its other types and has flying.")
}

#[pyfunction]
fn is_slime_counter_creature_settings_text(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(
        "Non-Horror creatures with slime counters on them lose all abilities and have base power and toughness 2/2.",
    )
}

#[pyfunction]
fn is_slime_counter_entry_attack_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "Whenever this creature enters or attacks, put a slime counter on ",
            "up to one other target creature."
        ))
}

#[pyfunction]
fn native_anthem_ward_clauses(material: &str) -> Option<(String, String)> {
    let text = material.split_whitespace().collect::<Vec<_>>().join(" ");
    let text = text.strip_suffix('.').unwrap_or(&text);
    let normalized = text.to_ascii_lowercase();
    let (grant_start, separator) = [" and has ward ", " and have ward "]
        .into_iter()
        .find_map(|word| normalized.rfind(word).map(|start| (start, word)))?;
    let mana = text.get(grant_start + separator.len()..)?;
    let price = mana.strip_prefix('{')?.strip_suffix('}')?;
    if price.is_empty() || !price.bytes().all(|digit| digit.is_ascii_digit()) {
        return None;
    }
    let power_clause = text.get(..grant_start)?;
    let power_normalized = normalized.get(..grant_start)?;
    let subject_end = power_normalized
        .rfind(" gets ")
        .or_else(|| power_normalized.rfind(" get "))?;
    let subject = power_clause.get(..subject_end)?;
    let is_each_other = power_normalized.starts_with("each other ");
    let (subject, power_result, verb) = if is_each_other {
        if separator != " and has ward "
            || !power_normalized.get(subject_end..)?.starts_with(" gets ")
        {
            return None;
        }
        let subject = subject.get(5..)?;
        let stats = power_clause.get(subject_end + " gets ".len()..)?;
        (subject, format!("{subject} get {stats}"), "have")
    } else {
        let verb = if separator == " and has ward " {
            "has"
        } else {
            "have"
        };
        (subject, power_clause.to_owned(), verb)
    };
    Some((
        format!("{power_result}."),
        format!("{subject} {verb} Ward {mana}."),
    ))
}

#[pyfunction]
fn opponents_with_fewer_creatures(
    controller: &str,
    players: Vec<(String, bool)>,
    creatures: Vec<String>,
) -> usize {
    compare_counts(controller, &players, &creatures, std::cmp::Ordering::Less)
}

#[pyfunction]
fn players_with_more_lands(
    controller: &str,
    players: Vec<(String, bool)>,
    lands: Vec<String>,
) -> usize {
    compare_counts(controller, &players, &lands, std::cmp::Ordering::Greater)
}

pub(crate) fn compare_seat_counts<'a>(
    controller: &str,
    active_seats: impl Iterator<Item = &'a str>,
    counts: &std::collections::HashMap<&str, usize>,
    order: std::cmp::Ordering,
) -> usize {
    let own = counts.get(controller).copied().unwrap_or(0);
    active_seats
        .filter(|&seat| {
            seat != controller && counts.get(seat).copied().unwrap_or(0).cmp(&own) == order
        })
        .count()
}

fn compare_counts(
    controller: &str,
    players: &[(String, bool)],
    members: &[String],
    order: std::cmp::Ordering,
) -> usize {
    let mut counts: std::collections::HashMap<&str, usize> =
        std::collections::HashMap::with_capacity(players.len());
    for member in members {
        *counts.entry(member.as_str()).or_insert(0) += 1;
    }
    compare_seat_counts(
        controller,
        players
            .iter()
            .filter_map(|(seat, active)| active.then_some(seat.as_str())),
        &counts,
        order,
    )
}

#[test]
fn compare_land_counts() {
    let seats = ["A", "B", "C", "D", "E"].map(|s| (s.to_owned(), s != "E"));
    let members = ["A", "B", "B", "B", "C", "E", "E"].map(String::from);
    assert_eq!(
        players_with_more_lands("A", seats.to_vec(), members.to_vec()),
        1
    );
    assert_eq!(
        opponents_with_fewer_creatures("A", seats.to_vec(), members.to_vec()),
        1
    );
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(opponents_with_fewer_creatures, module)?)?;
    module.add_function(wrap_pyfunction!(players_with_more_lands, module)?)?;
    module.add_function(wrap_pyfunction!(native_anthem_ward_clauses, module)?)?;
    module.add_function(wrap_pyfunction!(
        is_slime_counter_entry_attack_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        is_slime_counter_creature_settings_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        source_flying_knight_setting_type_first,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        is_battlefield_source_additional_land_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_half_controlled_subtype_count_subject,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        half_battlefield_count_rounded_down,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_live_battlefield_quantity_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_live_battlefield_quantity_alias,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_live_numeric_creature_quantity,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_live_opponent_creature_color,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_attack_treasure_damage_result,
        module
    )?)?;
    Ok(())
}
