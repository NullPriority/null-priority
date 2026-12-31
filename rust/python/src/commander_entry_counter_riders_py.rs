use pyo3::prelude::*;

#[pyfunction]
pub fn commander_entry_counter_riders(
    commander: bool,
    entered_turn: u64,
    current_turn: u64,
    creature: bool,
    planeswalker: bool,
) -> Option<Vec<&'static str>> {
    _np_rules_native::commander_entry_counter_riders::commander_entry_counter_riders(
        commander,
        entered_turn,
        current_turn,
        creature,
        planeswalker,
    )
}
