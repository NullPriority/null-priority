use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_florian_look_trigger(text: &str) -> bool {
    text.to_lowercase()
        == "at the beginning of each of your postcombat main phases, look at the top x cards of your library, where x is the total amount of life your opponents lost this turn. exile one of those cards and put the rest on the bottom of your library in a random order. you may play the exiled card this turn."
}

#[pyfunction]
fn native_opponent_life_lost_total(rows: Vec<(bool, i64)>) -> Option<i64> {
    rows.into_iter()
        .try_fold(0_i64, |total, (opponent, amount)| {
            if amount < 0 {
                None
            } else if opponent {
                total.checked_add(amount)
            } else {
                Some(total)
            }
        })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_florian_look_trigger, module)?)?;
    module.add_function(wrap_pyfunction!(native_opponent_life_lost_total, module)?)?;
    Ok(())
}
