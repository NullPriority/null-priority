//! Keyword-bearing fixed multipliers reuse the established resolution snapshot.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_power_doubling_vigilance_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Double the power of each other creature you control until end of turn. ",
        "Those creatures gain vigilance until end of turn."
    ))
}

#[pyfunction]
fn native_stat_multiplier_keyword(
    factor: u8,
    stat: &str,
    first_strike: bool,
    trample: bool,
    vigilance: bool,
) -> PyResult<Option<&'static str>> {
    match (first_strike, trample, vigilance) {
        (false, false, false) => Ok(None),
        (true, false, false) => Ok(Some("First Strike")),
        (false, true, false) if factor == 2 && stat == "power and toughness" => Ok(Some("Trample")),
        (false, false, true) if factor == 2 && stat == "power" => Ok(Some("Vigilance")),
        _ => Err(PyValueError::new_err(
            "The multiplier keyword must match its fixed factor and characteristic",
        )),
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_power_doubling_vigilance_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_stat_multiplier_keyword, module)?)?;
    Ok(())
}
