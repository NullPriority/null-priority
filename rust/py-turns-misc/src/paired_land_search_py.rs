use pyo3::prelude::*;

#[pyfunction]
fn paired_land_search_roles(rows: Vec<(String, Vec<String>)>) -> (Vec<Vec<String>>, bool) {
    _np_rules_native::paired_land_search::paired_land_search_roles(rows)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(paired_land_search_roles, module)?)
}
