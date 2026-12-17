//! One delayed trigger for every eligible production unit used on a cast.
#[cfg(feature = "python")]
use pyo3::prelude::*;

#[cfg_attr(feature = "python", pyfunction)]
fn commander_spend_scry(
    producer: &str,
    caster: &str,
    owner: &str,
    designated: bool,
    units: u32,
) -> u32 {
    if designated && producer == caster && owner == caster {
        units
    } else {
        0
    }
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(commander_spend_scry, module)?)
}

#[cfg(test)]
mod tests {
    use super::commander_spend_scry;

    #[test]
    fn commander_spend_count() {
        assert_eq!(commander_spend_scry("A", "A", "A", true, 2), 2);
        assert_eq!(commander_spend_scry("A", "A", "A", true, 0), 0);
        assert_eq!(commander_spend_scry("A", "A", "A", false, 1), 0);
        assert_eq!(commander_spend_scry("A", "A", "B", true, 1), 0);
        assert_eq!(commander_spend_scry("B", "A", "A", true, 1), 0);
    }
}
