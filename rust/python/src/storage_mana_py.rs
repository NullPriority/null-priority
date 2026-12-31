use _np_rules_native::storage_mana as inner;
use pyo3::prelude::*;

#[pyfunction]
pub fn storage_split(colors: &str, x: u64, amounts: [u64; 6]) -> Option<[u64; 6]> {
    inner::storage_split(colors, x, amounts)
}
