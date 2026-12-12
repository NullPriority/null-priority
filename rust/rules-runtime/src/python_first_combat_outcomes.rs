use pyo3::prelude::*;
use pyo3::types::PyInt;

fn normalize(text: &str) -> String {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('’', "'")
}

#[pyfunction]
fn source_blocked_extra_combat_subject(text: &str) -> Option<&str> {
    text.strip_prefix("Whenever ")?.strip_suffix(concat!(
        " becomes blocked, untap each creature you control. ",
        "After this phase, there is an additional combat phase."
    ))
}

#[pyfunction]
fn must_be_blocked_each_combat_subject(text: &str) -> Option<&str> {
    text.strip_suffix(" must be blocked each combat this turn if able.")
}

#[pyfunction]
fn matches_first_attack_combat_untap(text: &str) -> bool {
    normalize(text).eq_ignore_ascii_case(concat!(
        "Whenever you attack, if it's the first combat phase of the turn, untap all attacking creatures. ",
        "They gain first strike until end of turn. After this phase, there is an additional combat phase.",
    ))
}

#[pyfunction]
fn matches_power_combat_untap(text: &str) -> bool {
    normalize(text).eq_ignore_ascii_case(concat!(
        "Whenever one or more creatures you control with power 7 or greater deal combat damage to a player, ",
        "untap all creatures you control. If it's the first combat phase of your turn, ",
        "there is an additional combat phase after this phase.",
    ))
}

#[pyfunction]
fn meets_committed_damage_power_threshold(event: &Bound<'_, PyAny>) -> PyResult<bool> {
    let power = event.getattr("source_combat_power")?;
    Ok(event.getattr("combat")?.is_truthy()?
        && event.getattr("target_kind")?.eq("player")?
        && event.getattr("was_dealt")?.is_truthy()?
        && event.getattr("source_zone")?.eq("battlefield")?
        && event.getattr("source_types")?.contains("creature")?
        && power.is_exact_instance_of::<PyInt>()
        && power.ge(7)?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        source_blocked_extra_combat_subject,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        must_be_blocked_each_combat_subject,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(matches_first_attack_combat_untap, module)?)?;
    module.add_function(wrap_pyfunction!(matches_power_combat_untap, module)?)?;
    module.add_function(wrap_pyfunction!(
        meets_committed_damage_power_threshold,
        module
    )?)?;
    Ok(())
}
