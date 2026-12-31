use pyo3::prelude::*;

#[pyfunction]
fn native_planar_vote(
    seats: Vec<String>,
    caster: &str,
    ballots: Vec<String>,
) -> Option<(Vec<String>, Option<String>)> {
    _np_rules_native::planar_vote::native_planar_vote(seats, caster, ballots)
}

#[pyfunction]
fn native_artifact_entry_line(line: &str) -> String {
    _np_rules_native::planar_vote::native_artifact_entry_line(line)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_planar_vote, module)?)?;
    module.add_function(wrap_pyfunction!(native_artifact_entry_line, module)?)?;
    Ok(())
}
