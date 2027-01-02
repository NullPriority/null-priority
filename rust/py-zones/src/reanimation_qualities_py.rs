use _np_rules_native::reanimation_qualities::quality_plan;
use pyo3::prelude::*;

#[pyfunction]
fn reanimation_qualities(
    quality: &str,
    battlefield: bool,
    phased_out: bool,
    previous: u64,
    current: u64,
    own_turn: bool,
) -> PyResult<(Option<&'static str>, u8)> {
    quality_plan(
        quality,
        battlefield,
        phased_out,
        previous,
        current,
        own_turn,
    )
    .map_err(pyo3::exceptions::PyValueError::new_err)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(reanimation_qualities, module)?)
}
