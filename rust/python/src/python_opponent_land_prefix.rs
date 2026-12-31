use crate::opponent_land_prefix as rules;
use pyo3::prelude::*;

#[pyfunction]
fn matches_opponent_land_prefix_trigger(text: &str) -> bool {
    rules::matches_trigger(text)
}

#[pyfunction]
fn read_through_first_library_land(
    top_first_objects: Vec<String>,
    is_current_land: &Bound<'_, PyAny>,
) -> PyResult<Vec<String>> {
    let mut prefix = Vec::new();
    for object_id in top_first_objects {
        let stop = is_current_land.call1((&object_id,))?.extract::<bool>()?;
        prefix.push(object_id);
        if stop {
            break;
        }
    }
    Ok(prefix)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        matches_opponent_land_prefix_trigger,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(read_through_first_library_land, module)?)?;
    Ok(())
}
