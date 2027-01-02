//! Python bindings for `_np_rules_native::layer_order`.

use _np_rules_native::layer_order::{EffectRow, Order};
use pyo3::prelude::*;

#[pyfunction]
pub fn order_layer_effects(rows: Vec<EffectRow>, legacy: bool) -> Option<Order> {
    _np_rules_native::layer_order::order(&rows, legacy)
}

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(order_layer_effects, module)?)?;
    Ok(())
}
