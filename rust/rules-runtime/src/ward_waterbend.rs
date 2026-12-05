use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_ward_waterbend_cost(text: &str) -> Option<u32> {
    let text = text.trim().to_lowercase();
    let material = text.strip_suffix('.').unwrap_or(&text);
    let rest = material
        .strip_prefix("ward—waterbend {")?
        .strip_suffix('}')?;
    if rest.is_empty() || rest.starts_with('0') || !rest.bytes().all(|x| x.is_ascii_digit()) {
        return None;
    }
    rest.parse::<u32>().ok().filter(|x| *x > 0)
}

#[pyfunction]
fn native_ward_waterbend_can_tap(
    controlled: bool,
    battlefield: bool,
    tapped: bool,
    phased: bool,
    artifact: bool,
    creature: bool,
) -> bool {
    controlled && battlefield && !tapped && !phased && (artifact || creature)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_ward_waterbend_cost, module)?)?;
    module.add_function(wrap_pyfunction!(native_ward_waterbend_can_tap, module)?)?;
    Ok(())
}
