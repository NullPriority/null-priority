//! PyO3 bindings for `_np_rules_native::convoke`.

use _np_rules_native::convoke::{self, Assignments, Mana, SearchGroup};
use pyo3::prelude::*;
use pyo3::types::PyTuple;

#[pyclass(name = "ConvokeSearch", module = "_np_rules_native")]
pub struct ConvokeSearch(convoke::ConvokeSearch);

#[pymethods]
impl ConvokeSearch {
    fn next_group(&mut self) -> Option<SearchGroup> {
        self.0.next_candidate_group()
    }
}

#[pyfunction]
pub fn convoke_remainders(base: Mana, colors: Vec<u8>) -> Option<Assignments> {
    convoke::remainders(base, &colors)
}

#[pyfunction]
pub fn convoke_search(base: Mana, colors: Vec<u8>) -> Option<ConvokeSearch> {
    convoke::ConvokeSearch::prepare(base, colors).map(ConvokeSearch)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("CONVOKE_SEARCH_ABI", 3)?;
    module.add(
        "CONVOKE_MANA_KEYS",
        PyTuple::new(module.py(), convoke::MANA_KEYS)?,
    )?;
    module.add(
        "CONVOKE_PAYMENT_SYMBOLS",
        PyTuple::new(module.py(), convoke::PAYMENT_SYMBOLS)?,
    )?;
    module.add_function(wrap_pyfunction!(convoke_remainders, module)?)?;
    module.add_class::<ConvokeSearch>()?;
    module.add_function(wrap_pyfunction!(convoke_search, module)?)?;
    Ok(())
}
