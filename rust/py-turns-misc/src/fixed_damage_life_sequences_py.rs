//! Python bindings for `_np_rules_native::fixed_damage_life_sequences`.

use pyo3::prelude::*;

#[pyfunction]
pub fn split_fixed_damage_life_clauses(
    material: &str,
    outer: &str,
    allow_sentences: bool,
) -> Option<(String, String)> {
    _np_rules_native::fixed_damage_life_sequences::split_fixed_damage_life_clauses(
        material,
        outer,
        allow_sentences,
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(split_fixed_damage_life_clauses, module)?)?;
    Ok(())
}
