use _np_rules_native::turn_retained_color::{self as inner, Production};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

#[pyfunction]
fn retained_power_total(powers: Vec<i64>) -> Option<u64> {
    inner::retained_power_total(powers)
}

#[pyfunction]
#[pyo3(signature = (mode, committed=None))]
fn turn_retained_color(mode: &str, committed: Option<u64>) -> PyResult<u64> {
    let production = match mode {
        "attack" => Production::Attack,
        "attacking_power" => Production::AttackingPower,
        "face_up" => Production::TurnFaceUp,
        "combat_damage" => Production::CombatDamage,
        _ => return Err(PyValueError::new_err("Unknown retained color source")),
    };
    production
        .amount(committed)
        .ok_or_else(|| PyValueError::new_err("Wrong committed quantity for retained mana"))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(retained_power_total, module)?)?;
    module.add_function(wrap_pyfunction!(turn_retained_color, module)?)
}
