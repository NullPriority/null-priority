#[cfg(feature = "python")]
use pyo3::prelude::*;

fn quality_plan(
    quality: &str,
    battlefield: bool,
    phased_out: bool,
    previous: u64,
    current: u64,
    own_turn: bool,
) -> Result<(Option<&'static str>, u8), &'static str> {
    let (keyword, scry) = match quality {
        "haste" => ("Haste", 0),
        "indestructible_own_turn_scry" => ("Indestructible", if own_turn { 2 } else { 0 }),
        _ => return Err("Unknown return quality"),
    };
    let arrived = battlefield && !phased_out && previous.checked_add(1) == Some(current);
    Ok((arrived.then_some(keyword), scry))
}

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(reanimation_qualities, module)?)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn raise_kernel() {
        let plan = |zone, phased, counter, turn| {
            quality_plan(
                "indestructible_own_turn_scry",
                zone,
                phased,
                3,
                counter,
                turn,
            )
            .unwrap()
        };
        assert_eq!(plan(true, false, 4, false), (Some("Indestructible"), 0));
        assert_eq!(plan(false, false, 4, true), (None, 2));
        assert_eq!(plan(true, true, 4, true), (None, 2));
        assert_eq!(plan(true, false, 6, true), (None, 2));
        assert_eq!(
            quality_plan("haste", true, false, 0, 1, true).unwrap(),
            (Some("Haste"), 0)
        );
    }
}
