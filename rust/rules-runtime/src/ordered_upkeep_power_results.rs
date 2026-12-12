use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_ordered_power_thresholds_valid(counter: u8, life: u8, win: u8, gain: u8) -> bool {
    0 < counter && counter < life && life < win && win <= 30 && (1..=30).contains(&gain)
}

#[pyfunction]
fn native_ordered_upkeep_power_thresholds(
    text: &str,
    regex: &Bound<'_, PyAny>,
) -> PyResult<Option<(u8, u8, u8, u8)>> {
    let found = regex.call_method1(
        "fullmatch",
        (
            concat!(
                r"At the beginning of your upkeep, put a \+1/\+1 counter on each creature you control ",
                r"if you control a creature with power (?P<counter>[1-9][0-9]?) or greater\. ",
                r"Then you gain (?P<gain>[1-9][0-9]?) life if you control a creature with power (?P<life>[1-9][0-9]?) or greater\. ",
                r"Then you win the game if you control a creature with power (?P<win>[1-9][0-9]?) or greater\.",
            ),
            text,
            regex.getattr("I")?,
        ),
    )?;
    if found.is_none() {
        return Ok(None);
    }
    let number = |key: &str| -> PyResult<u8> {
        found
            .get_item(key)?
            .extract::<String>()?
            .parse::<u8>()
            .map_err(|_| pyo3::exceptions::PyValueError::new_err("Invalid power threshold"))
    };
    let result = (
        number("counter")?,
        number("life")?,
        number("win")?,
        number("gain")?,
    );
    Ok(
        native_ordered_power_thresholds_valid(result.0, result.1, result.2, result.3)
            .then_some(result),
    )
}

#[pyfunction]
fn native_surveil_graveyard_transform_subject(text: &str) -> Option<String> {
    let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let prefix =
        "surveil 1. then if you have seven or more cards in your graveyard, you may transform ";
    let head = normalized.get(..prefix.len())?;
    if !head.eq_ignore_ascii_case(prefix) {
        return None;
    }
    let subject = normalized[prefix.len()..].strip_suffix('.')?;
    (!subject.is_empty()).then(|| subject.to_owned())
}

#[pyfunction]
fn native_surveil_graveyard_transform_ready(graveyard_count: usize) -> bool {
    graveyard_count >= 7
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_surveil_graveyard_transform_subject,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_surveil_graveyard_transform_ready,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_ordered_power_thresholds_valid,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_ordered_upkeep_power_thresholds,
        module
    )?)?;
    Ok(())
}
