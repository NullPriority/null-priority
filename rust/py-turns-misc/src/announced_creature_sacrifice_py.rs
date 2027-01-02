use pyo3::prelude::*;

#[pyfunction]
pub fn announced_creature_sacrifice(text: &str) -> Option<(&'static str, &'static str)> {
    _np_rules_native::announced_creature_sacrifice::announced_creature_sacrifice(text)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(announced_creature_sacrifice, module)?)?;
    Ok(())
}
