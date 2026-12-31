use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_opponent_player_protection_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("You have protection from each of your opponents.")
        || text.eq_ignore_ascii_case("You have protection from each of your opponents")
}

#[pyfunction]
fn native_opponent_protection_seats(seats: Vec<String>, player: &str) -> PyResult<Vec<String>> {
    let mut seen = std::collections::HashSet::new();
    if player.is_empty()
        || !seats.iter().any(|s| s == player)
        || seats
            .iter()
            .any(|s| s.is_empty() || !seen.insert(s.clone()))
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Protection requires distinct current seats and its controller",
        ));
    }
    Ok(seats.into_iter().filter(|seat| seat != player).collect())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_opponent_player_protection_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_opponent_protection_seats, module)?)?;
    Ok(())
}
