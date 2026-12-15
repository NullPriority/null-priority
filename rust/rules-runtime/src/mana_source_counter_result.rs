#[path = "public_board_mana.rs"]
mod public_board;
use pyo3::prelude::*;
use pyo3::types::PyModule;

struct CounterResult {
    name: &'static str,
    event_prefix: &'static str,
    operation: &'static str,
    output: &'static str,
}

const COUNTER_RESULTS: &[CounterResult] = &[
    CounterResult {
        name: "point",
        event_prefix: "counter.place.mana",
        operation: "place_mana_point_counter",
        output: "Add {C}.",
    },
    CounterResult {
        name: "nest",
        event_prefix: "counter.place.mana.nest",
        operation: "place_mana_nest_counter",
        output: "Add one mana of any color.",
    },
    CounterResult {
        name: "pressure",
        event_prefix: "counter.place.mana.pressure",
        operation: "place_mana_pressure_counter",
        output: "Add one mana of any color.",
    },
    CounterResult {
        name: "charge",
        event_prefix: "counter.place.mana.charge",
        operation: "place_mana_charge_counter",
        output: "Add {R}.",
    },
    CounterResult {
        name: "stash",
        event_prefix: "counter.place.mana.stash",
        operation: "place_mana_stash_counter",
        output: "Add {R}.",
    },
];

fn result_for_name(name: &str) -> Option<&'static CounterResult> {
    COUNTER_RESULTS.iter().find(|result| result.name == name)
}

#[pyfunction]
fn native_mana_counter_result_parts(text: &str) -> Option<(&'static str, String)> {
    let text = text.trim().to_lowercase();
    let (name, receiver) = text
        .strip_prefix("put a ")?
        .strip_suffix('.')?
        .split_once(" counter on ")?;
    let result = result_for_name(name)?;
    Some((result.name, receiver.to_owned()))
}

#[pyfunction]
fn native_mana_counter_output(name: &str) -> Option<&'static str> {
    Some(result_for_name(name)?.output)
}

#[pyfunction]
fn native_mana_counter_operation_name(operation: &str) -> Option<&'static str> {
    COUNTER_RESULTS
        .iter()
        .find(|result| result.operation == operation)
        .map(|result| result.name)
}

#[pyfunction]
fn native_mana_counter_event_prefix(name: &str) -> Option<&'static str> {
    Some(result_for_name(name)?.event_prefix)
}

#[pyfunction]
#[pyo3(signature = (event_id, payment_id, name=None))]
fn native_mana_counter_event_source(
    event_id: &str,
    payment_id: &str,
    name: Option<&str>,
) -> Option<String> {
    if payment_id.is_empty() {
        return None;
    }
    for result in COUNTER_RESULTS {
        if name.is_some_and(|name| name != result.name) {
            continue;
        }
        let prefix = format!("{}:{payment_id}:", result.event_prefix);
        let Some((source, ordinal)) = event_id
            .strip_prefix(prefix.as_str())
            .and_then(|tail| tail.rsplit_once(':'))
        else {
            continue;
        };
        if !source.is_empty()
            && !ordinal.is_empty()
            && ordinal.bytes().all(|byte| byte.is_ascii_digit())
            && (ordinal == "0" || !ordinal.starts_with('0'))
        {
            return Some(source.to_owned());
        }
    }
    None
}

/// Parse only a one-to-two mana change with the same payment options.
#[pyfunction]
fn native_controlled_power_mana(text: &str) -> Option<(u8, Option<String>)> {
    let text = text.to_ascii_lowercase();
    let (base, predicate) = text.split_once(". if you control a creature with power ")?;
    let (digits, enhanced) = predicate.split_once(" or greater, add ")?;
    if digits.is_empty()
        || digits.len() > 2
        || digits.starts_with('0')
        || !digits.bytes().all(|c| c.is_ascii_digit())
    {
        return None;
    }
    let threshold = digits.parse().ok()?;
    if base == "add one mana of any color" && enhanced == "two mana of any one color instead." {
        return Some((threshold, None));
    }
    let mana = base.strip_prefix("add ")?;
    if !matches!(mana, "{w}" | "{u}" | "{b}" | "{r}" | "{g}" | "{c}")
        || enhanced != format!("{mana}{mana} instead.")
    {
        return None;
    }
    Some((threshold, Some(mana[1..2].to_ascii_uppercase())))
}

/// Preserve the numeric bound when the controller qualifier follows the power clause.
#[pyfunction]
fn native_mana_power_count(text: &str) -> Option<String> {
    let normalized = text.to_ascii_lowercase();
    let threshold = normalized
        .strip_prefix("creature with power ")?
        .strip_suffix(" or greater you control")?;
    if threshold.is_empty()
        || threshold.len() > 2
        || threshold.starts_with('0')
        || !threshold.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    Some(format!(
        "creature you control with power {threshold} or greater"
    ))
}

#[pyfunction]
fn native_mana_history_count(text: &str) -> Option<&'static str> {
    match text.to_ascii_lowercase().as_str() {
        "card you've drawn this turn"
        | "card you’ve drawn this turn"
        | "card you drew this turn" => Some("the number of cards you drew this turn"),
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_controlled_power_mana, module)?)?;
    public_board::register(module)?;
    module.add_function(wrap_pyfunction!(native_mana_history_count, module)?)?;
    module.add_function(wrap_pyfunction!(native_mana_power_count, module)?)?;
    module.add_function(wrap_pyfunction!(native_mana_counter_result_parts, module)?)?;
    module.add_function(wrap_pyfunction!(native_mana_counter_output, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_mana_counter_operation_name,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_mana_counter_event_prefix, module)?)?;
    module.add_function(wrap_pyfunction!(native_mana_counter_event_source, module)?)?;
    Ok(())
}
