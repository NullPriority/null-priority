use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_entrant_power_counter_text(
    body: &str,
    source_names: Vec<String>,
    regex: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let body = regex.call_method1(
        "fullmatch",
        (
            r"Put a \+1/\+1 counter on that creature if its power is less than (?P<compare>[^.]+)['’]s power\. Otherwise, put a \+1/\+1 counter on (?P<recipient>[^.]+)\.",
            body,
            regex.getattr("I")?,
        ),
    )?;
    if body.is_none() || source_names.is_empty() {
        return Ok(false);
    }
    let compare = body.get_item("compare")?.extract::<String>()?;
    let recipient = body.get_item("recipient")?.extract::<String>()?;
    let is_source = |value: &str| {
        let folded = value.to_lowercase();
        folded == "this creature"
            || source_names
                .iter()
                .any(|name| name.to_lowercase() == folded)
    };
    Ok(is_source(&compare) && is_source(&recipient))
}

#[pyfunction]
fn native_entry_counter_selects_entrant(entrant_power: i64, source_power: i64) -> bool {
    entrant_power < source_power
}

#[pyfunction]
fn native_entrant_current_power_counters_text(body: &str) -> bool {
    body.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("put x +1/+1 counters on it, where x is its power.")
}

#[pyfunction]
fn native_entrant_current_power_counter_amount(power: i64) -> i64 {
    power.max(0)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_entrant_power_counter_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_counter_selects_entrant,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_entrant_current_power_counters_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_entrant_current_power_counter_amount,
        module
    )?)?;
    Ok(())
}
