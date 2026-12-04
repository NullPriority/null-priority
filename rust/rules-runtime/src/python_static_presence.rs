use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PySet, PyString, PyTuple, PyType};

pub(crate) fn is_static_program(program: &Bound<'_, PyAny>) -> PyResult<bool> {
    let py = program.py();
    let ability = program.getattr(intern!(py, "ability_id"))?;
    match ability
        .cast_exact::<PyString>()
        .ok()
        .and_then(|name| name.to_str().ok())
    {
        Some(name) => Ok(name.starts_with("static:")),
        None => ability
            .call_method1(intern!(py, "startswith"), ("static:",))?
            .is_truthy(),
    }
}

#[pyfunction]
pub fn static_component_program_present(
    programs: &Bound<'_, PyAny>,
    coverage_marker: &Bound<'_, PyString>,
) -> PyResult<bool> {
    let py = programs.py();
    for program in programs.try_iter()? {
        let program = program?;
        let zone = program.getattr(intern!(py, "active_zone"))?;
        let active = match zone
            .cast_exact::<PyString>()
            .ok()
            .and_then(|zone| zone.to_str().ok())
        {
            Some(zone) => matches!(zone, "all" | "battlefield"),
            None => PySet::new(py, ["all", "battlefield"])?.contains(&zone)?,
        };
        if !active {
            continue;
        }
        if (is_static_program(&program)?
            && program
                .getattr(intern!(py, "event"))?
                .eq(intern!(py, "characteristics.evaluate"))?
            && program.getattr(intern!(py, "handlers"))?.is_truthy()?)
            || program
                .getattr(intern!(py, "coverage"))?
                .contains(coverage_marker)?
        {
            return Ok(true);
        }
    }
    Ok(false)
}

#[pyfunction]
pub fn split_static_component_fragments<'py>(
    fragments: &Bound<'py, PyAny>,
    component_type: &Bound<'py, PyType>,
    scope_type: Option<&Bound<'py, PyType>>,
) -> PyResult<(Bound<'py, PySet>, Bound<'py, PyTuple>)> {
    partition_static_component_fragments(fragments.try_iter()?, component_type, scope_type)
}

pub(crate) fn partition_static_component_fragments<'py>(
    fragments: impl Iterator<Item = PyResult<Bound<'py, PyAny>>>,
    component_type: &Bound<'py, PyType>,
    scope_type: Option<&Bound<'py, PyType>>,
) -> PyResult<(Bound<'py, PySet>, Bound<'py, PyTuple>)> {
    let py = component_type.py();
    let keys = PySet::empty(py)?;
    let mut scopes = Vec::new();
    for fragment in fragments {
        let fragment = fragment?;
        if fragment.is_instance(component_type.as_any())? {
            keys.add(fragment.getattr(intern!(py, "semantic_key"))?)?;
        }
        if let Some(scope_type) = scope_type {
            if fragment.is_instance(scope_type.as_any())? {
                scopes.push(fragment);
            }
        }
    }
    Ok((keys, PyTuple::new(py, scopes)?))
}
