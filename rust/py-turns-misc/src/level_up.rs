use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_level_up_granted_attack(text: &str) -> bool {
    text.to_lowercase()
        == "whenever this creature attacks, double the number of +1/+1 counters on it. then if it has power 10 or greater, draw a card."
}

#[pyfunction]
fn native_level_up_power_qualifies(power: i64) -> bool {
    power >= 10
}

#[pyfunction]
fn native_combat_quest_draw(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever a creature you control deals combat damage to a player, ",
        "put a quest counter on this enchantment. Then if it has four or more quest counters on it, draw a card.",
    ))
}

#[pyfunction]
fn native_combat_quest_qualifies(count: i64) -> bool {
    count >= 4
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_level_up_granted_attack, module)?)?;
    module.add_function(wrap_pyfunction!(native_level_up_power_qualifies, module)?)?;
    module.add_function(wrap_pyfunction!(native_combat_quest_draw, module)?)?;
    module.add_function(wrap_pyfunction!(native_combat_quest_qualifies, module)?)?;
    Ok(())
}
