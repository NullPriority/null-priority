//! Python bindings for `_np_rules_native::hybrid_warp`.

use pyo3::prelude::*;

#[pyfunction]
pub fn native_hybrid_warp_price(oracle_line: &str) -> Option<(String, [String; 2])> {
    _np_rules_native::hybrid_warp::hybrid_warp_price(oracle_line)
        .map(|(cost, colors)| (cost, colors.map(|color| color.to_string())))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_hybrid_warp_price, module)?)?;
    Ok(())
}
