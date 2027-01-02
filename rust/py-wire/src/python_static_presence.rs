use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet, PyString, PyTuple, PyType};

/// Group the already collected plan by physical source and program.
#[pyfunction]
pub fn index_static_effect_sources<'py>(
    effects: &Bound<'py, PyAny>,
    participants: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = effects.py();
    let index = PyDict::new(py);
    for effect in effects.try_iter()? {
        let effect = effect?;
        let id = effect.getattr(intern!(py, "effect_id"))?;
        let producer = participants.call_method1(intern!(py, "get"), (&id,))?;
        if producer.is_none() {
            continue;
        }
        let layer = effect.getattr(intern!(py, "layer"))?;
        let fields = PyTuple::new(py, [id, layer])?;
        if let Some(group) = index.get_item(&producer)? {
            group.cast_into_exact::<PyList>()?.append(fields)?;
        } else {
            index.set_item(producer, PyList::new(py, [fields])?)?;
        }
    }
    Ok(index)
}

/// Filter the already collected effect plan with the existing live ability-start read.
#[pyfunction]
pub fn select_eligible_static_effects<'py>(
    effects: &Bound<'py, PyAny>,
    producers: &Bound<'py, PyAny>,
    host: &Bound<'py, PyAny>,
    ability_layer: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = effects.py();
    let mut result = Vec::new();
    for effect in effects.try_iter()? {
        let effect = effect?;
        let producer = producers.call_method1(
            intern!(py, "get"),
            (effect.getattr(intern!(py, "effect_id"))?,),
        )?;
        let source = if producer.is_none() {
            py.None().into_bound(py)
        } else {
            host.getattr(intern!(py, "state"))?
                .getattr(intern!(py, "cards"))?
                .call_method1(intern!(py, "get"), (producer.get_item(0)?,))?
        };
        if effect.getattr(intern!(py, "layer"))?.eq(ability_layer)?
            && !source.is_none()
            && host
                .call_method1(
                    intern!(py, "_static_component_presence_at_ability_start"),
                    (source, producer.get_item(1)?),
                )?
                .is(&false.into_pyobject(py)?)
        {
            continue;
        }
        result.push(effect);
    }
    PyTuple::new(py, result)
}

#[pyfunction]
pub fn effects_remove_static_components(
    effects: &Bound<'_, PyAny>,
    removals: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let py = effects.py();
    for effect in effects.try_iter()? {
        for operation in effect?.getattr(intern!(py, "operations"))?.try_iter()? {
            if removals.contains(operation?.getattr(intern!(py, "op"))?)? {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[pyfunction]
pub fn plain_static_component_source(source: &Bound<'_, PyAny>) -> PyResult<bool> {
    let py = source.py();
    Ok(source
        .getattr(intern!(py, "object_kind"))?
        .eq(intern!(py, "card"))?
        && source.getattr(intern!(py, "active_face"))?.is_none()
        && source.getattr(intern!(py, "shared_type_doors"))?.is_none()
        && source
            .getattr(intern!(py, "permanent_composition"))?
            .is_none()
        && !source.getattr(intern!(py, "face_down"))?.is_truthy()?
        && !source.getattr(intern!(py, "annotations"))?.is_truthy()?
        && !source.getattr(intern!(py, "attachments"))?.is_truthy()?
        && !source.getattr(intern!(py, "attached_to"))?.is_truthy()?
        && !source
            .getattr(intern!(py, "temporary_keywords"))?
            .is_truthy()?
        && !source.getattr(intern!(py, "counters"))?.is_truthy()?
        && source.getattr(intern!(py, "suspected_at"))?.is_none())
}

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

fn plain_annotations<'a, 'py>(value: &'a Bound<'py, PyAny>) -> Option<&'a Bound<'py, PyDict>> {
    let value = value.cast_exact::<PyDict>().ok()?;
    // Even an exact dict may invoke an overloaded equality check on lookup.
    value
        .iter()
        .all(|(key, _)| key.is_exact_instance_of::<PyString>())
        .then_some(value)
}

fn annotated_characteristics<'py>(
    annotations: &Bound<'py, PyDict>,
    key: &Bound<'py, PyString>,
) -> Option<Option<Bound<'py, PyDict>>> {
    let value = annotations.get_item(key).ok()?;
    match value {
        Some(value) if !value.is_none() => Some(Some(plain_annotations(&value)?.clone())),
        _ => Some(None),
    }
}

#[pyfunction]
pub fn annotation_planes_absent(annotations: &Bound<'_, PyAny>) -> bool {
    let Some(annotations) = plain_annotations(annotations) else {
        return false;
    };
    let py = annotations.py();
    [
        intern!(py, "copy_overrides"),
        intern!(py, "object_characteristics"),
        intern!(py, "token_characteristics"),
    ]
    .into_iter()
    .all(|key| matches!(annotations.get_item(key), Ok(None)))
}

fn fragment_tuple<'py>(
    py: Python<'py>,
    value: Option<Bound<'py, PyAny>>,
) -> Option<Bound<'py, PyTuple>> {
    let Some(value) = value else {
        return Some(PyTuple::empty(py));
    };
    if let Ok(list) = value.cast_exact::<PyList>() {
        return Some(list.to_tuple());
    }
    value.cast_into_exact::<PyTuple>().ok()
}

fn annotation_fragment_parts<'py>(
    annotations: &Bound<'py, PyAny>,
) -> Option<(Bound<'py, PyTuple>, Bound<'py, PyTuple>)> {
    let annotations = plain_annotations(annotations)?;
    let py = annotations.py();
    let fragments_key = intern!(py, "ability_fragments");
    let mut fragments = None;
    if let Some(copy) = annotated_characteristics(annotations, intern!(py, "copy_overrides"))? {
        fragments = copy.get_item(fragments_key).ok()?;
    }
    if fragments.is_none() {
        let characteristics =
            annotated_characteristics(annotations, intern!(py, "object_characteristics"))?;
        let characteristics = match characteristics {
            Some(object) if !object.is_empty() => Some(object),
            _ => annotated_characteristics(annotations, intern!(py, "token_characteristics"))?,
        };
        if let Some(characteristics) = characteristics {
            fragments = characteristics.get_item(fragments_key).ok()?;
        }
    }
    let fragments = fragment_tuple(py, fragments)?;
    let grants = annotations
        .get_item(intern!(py, "granted_ability_fragments"))
        .ok()?
        .filter(|value| !value.is_none());
    Some((fragments, fragment_tuple(py, grants)?))
}

#[pyfunction]
pub fn read_battlefield_static_fragments<'py>(
    annotations: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let Some((fragments, grants)) = annotation_fragment_parts(annotations) else {
        return Ok(None);
    };
    if grants.is_empty() {
        return Ok(Some(fragments));
    }
    if fragments.is_empty() {
        return Ok(Some(grants));
    }
    let combined: Vec<_> = fragments.iter().chain(grants.iter()).collect();
    PyTuple::new(annotations.py(), combined).map(Some)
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
