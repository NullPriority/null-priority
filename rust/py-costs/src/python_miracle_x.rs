//! A single announced X in a resolving alternative replaces all printed X units.
use pyo3::prelude::*;
use pyo3::types::PyInt;

#[pyfunction]
fn miracle_x_generic(base: u64, chosen: &Bound<'_, PyAny>) -> Option<u64> {
    if !chosen.is_exact_instance_of::<PyInt>() {
        return None;
    }
    base.checked_add(chosen.extract::<u64>().ok()?)
}

#[pyfunction]
fn granted_miracle_price(type_line: &str, mana_cost: &str, discount: u64) -> Option<String> {
    let types = type_line.split('—').next()?;
    if discount == 0 || !types.split_whitespace().any(|word| word == "Enchantment") {
        return None;
    }
    let mut cost = mana_cost;
    let mut generic = 0u64;
    if cost.is_empty() {
        return None;
    }
    if let Some((digits, rest)) = cost.strip_prefix('{')?.split_once('}') {
        if digits.bytes().all(|b| b.is_ascii_digit()) {
            generic = digits.parse().ok()?;
            if generic.to_string() != digits {
                return None;
            }
            cost = rest;
        }
    }
    let mut tail = cost;
    while !tail.is_empty() {
        let (symbol, rest) = tail.strip_prefix('{')?.split_once('}')?;
        if !matches!(symbol, "W" | "U" | "B" | "R" | "G" | "C") {
            return None;
        }
        tail = rest;
    }
    let reduced = crate::plot_cost_reduction::reduce(generic, vec![discount]);
    Some(if reduced == 0 && !cost.is_empty() {
        cost.to_owned()
    } else {
        format!("{{{reduced}}}{cost}")
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(granted_miracle_price, module)?)?;
    module.add_function(wrap_pyfunction!(miracle_x_generic, module)?)?;
    Ok(())
}
