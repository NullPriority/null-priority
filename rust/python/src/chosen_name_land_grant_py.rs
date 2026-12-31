use pyo3::prelude::*;

#[pyfunction]
pub fn chosen_name_lands(
    chosen_name: &str,
    objects: Vec<(String, String, bool, Vec<String>)>,
) -> Option<Vec<(String, String)>> {
    _np_rules_native::chosen_name_land_grant::chosen_name_lands(chosen_name, objects)
}
