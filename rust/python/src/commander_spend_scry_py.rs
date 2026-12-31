use pyo3::prelude::*;

#[pyfunction]
pub fn commander_spend_scry(
    producer: &str,
    caster: &str,
    owner: &str,
    designated: bool,
    units: u32,
) -> u32 {
    _np_rules_native::commander_spend_scry::commander_spend_scry(
        producer, caster, owner, designated, units,
    )
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(commander_spend_scry, module)?)
}
