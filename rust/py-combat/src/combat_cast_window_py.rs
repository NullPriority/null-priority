use pyo3::prelude::*;

#[pyfunction]
pub fn combat_cast_window(
    turn: &str,
    phase: &str,
    own_turn: bool,
    caster_present: bool,
    active_present: bool,
) -> bool {
    _np_rules_native::combat_cast_window::combat_cast_window(
        turn,
        phase,
        own_turn,
        caster_present,
        active_present,
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("COMBAT_CAST_WINDOW_ABI", 1)?;
    module.add_function(wrap_pyfunction!(combat_cast_window, module)?)
}
