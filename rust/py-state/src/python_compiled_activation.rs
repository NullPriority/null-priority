//! Select live compiled activation candidates and assemble their typed catalog.

#![allow(unsafe_code)] // Audited Phase 5.1 FFI boundary inside np-python; keep np-rules-native safe.
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet, PyString, PyTuple};
use pyo3::{PyTypeInfo, intern};

// Internal characteristic reads share the immutable typed catalog.
// Public projections still encode a fresh descriptor for each ability.
#[pyclass(frozen)]
pub struct CompiledActivationModels {
    #[pyo3(get)]
    models: Py<PyTuple>,
}

#[pymethods]
impl CompiledActivationModels {
    #[new]
    fn new(models: Py<PyTuple>) -> Self {
        Self { models }
    }

    fn __deepcopy__<'py>(slf: Bound<'py, Self>, _memo: &Bound<'py, PyAny>) -> Bound<'py, Self> {
        slf
    }

    fn __traverse__(&self, visit: pyo3::gc::PyVisit<'_>) -> Result<(), pyo3::gc::PyTraverseError> {
        visit.call(&self.models)
    }
}

/// The stock printing and card own their face fields. Return a compact
/// input pair for the existing native catalog collector.
#[pyfunction]
pub fn prepared_activation_faces<'py>(
    faces: &Bound<'py, PyAny>,
    active_face: &Bound<'py, PyAny>,
) -> Option<(Bound<'py, PyString>, Bound<'py, PyTuple>)> {
    let py = faces.py();
    let faces = faces.cast_exact::<PyTuple>().ok()?;
    let front = intern!(py, "front");
    let mut names = Vec::with_capacity(faces.len());
    for face in faces.iter_borrowed() {
        let face = face.cast_exact::<PyDict>().ok()?;
        if !face
            .iter()
            .all(|(key, _)| key.is_exact_instance_of::<PyString>())
        {
            return None;
        }
        let value = face.get_item(intern!(py, "name")).ok()?;
        let name = match value {
            None => front.clone(),
            Some(value) if value.is_none() => front.clone(),
            Some(value) => {
                let name = value.cast_into_exact::<PyString>().ok()?;
                if name.to_str().ok()?.is_empty() {
                    front.clone()
                } else {
                    name
                }
            }
        };
        names.push(name);
    }
    let printed_face = || names.first().cloned().unwrap_or_else(|| front.clone());
    let expected = if active_face.is_none() {
        printed_face()
    } else {
        let name = active_face.cast_exact::<PyString>().ok()?;
        if name.to_str().ok()?.is_empty() {
            printed_face()
        } else {
            name.clone()
        }
    };
    Some((expected, PyTuple::new(py, names).ok()?))
}

const CATALOG_PREFIX: &str = "ability:catalog:";
const ACTIVATION_ZONES: [&str; 5] = ["battlefield", "hand", "graveyard", "exile", "command"];

#[pyfunction]
#[pyo3(signature = (programs, expected_face, face_ids, host, card, lower_current, sort_keys, room_is_active=None))]
pub fn collect_compiled_activated_abilities<'py>(
    programs: &Bound<'py, PyAny>,
    expected_face: &Bound<'py, PyAny>,
    face_ids: &Bound<'py, PyTuple>,
    host: &Bound<'py, PyAny>,
    card: &Bound<'py, PyAny>,
    lower_current: &Bound<'py, PyAny>,
    sort_keys: &Bound<'py, PyTuple>,
    room_is_active: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = programs.py();
    // As with sorted(), consume the entire reader and leave its list untouched
    // before any live source, scope, or admission callback is invoked.
    let programs = PyList::type_object(py)
        .call1((programs,))?
        .cast_into::<PyList>()?;
    sort_by(&programs, &sort_keys.get_item(0)?)?;
    let entries = PyDict::new(py);
    for program in programs.iter() {
        if program
            .getattr(intern!(py, "provenance"))?
            .call_method1(intern!(py, "get"), (intern!(py, "granted_only"),))?
            .is_truthy()?
            || !allows_activation_zone(&program.getattr(intern!(py, "active_zone"))?)?
        {
            continue;
        }
        let face = normalized_face(&program, face_ids)?;
        if let Some(room_is_active) = room_is_active {
            if !room_is_active.call1((card, &program))?.is_truthy()? {
                continue;
            }
        } else if face.is_truthy()? && face.ne(expected_face)? {
            continue;
        }
        for ability in lower_current.call1((host, card, &program))?.try_iter()? {
            merge_ability(&entries, &program, ability?)?;
        }
    }
    let abilities = PyList::empty(py);
    for entry in entries.values().iter() {
        abilities.append(entry.cast_into::<PyTuple>()?.get_item(0)?)?;
    }
    sort_by(&abilities, &sort_keys.get_item(1)?)?;
    Ok(abilities.to_tuple())
}

fn sort_by(rows: &Bound<'_, PyList>, key: &Bound<'_, PyAny>) -> PyResult<()> {
    let py = rows.py();
    let kwargs = PyDict::new(py);
    kwargs.set_item(intern!(py, "key"), key)?;
    rows.call_method(intern!(py, "sort"), (), Some(&kwargs))?;
    Ok(())
}

fn allows_activation_zone(zone: &Bound<'_, PyAny>) -> PyResult<bool> {
    match zone
        .cast_exact::<PyString>()
        .ok()
        .and_then(|zone| zone.to_str().ok())
    {
        Some(zone) => Ok(ACTIVATION_ZONES.contains(&zone)),
        None => PySet::new(zone.py(), ACTIVATION_ZONES)?.contains(zone),
    }
}

fn normalized_face<'py>(
    program: &Bound<'py, PyAny>,
    face_ids: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = program.py();
    let raw = program
        .getattr(intern!(py, "provenance"))?
        .call_method1(intern!(py, "get"), (intern!(py, "face_id"),))?;
    let face = if raw.is_truthy()? {
        raw.str()?.call_method0(intern!(py, "strip"))?
    } else {
        intern!(py, "").clone().into_any()
    };
    if face.eq(intern!(py, "front"))? && !face_ids.is_empty() {
        face_ids.get_item(0)
    } else if face.eq(intern!(py, "back"))? && face_ids.len() == 2 {
        face_ids.get_item(1)
    } else {
        Ok(face)
    }
}

fn merge_ability<'py>(
    entries: &Bound<'py, PyDict>,
    program: &Bound<'py, PyAny>,
    ability: Bound<'py, PyAny>,
) -> PyResult<()> {
    let py = entries.py();
    let ability_id = intern!(py, "ability_id");
    let carrier = program
        .getattr(ability_id)?
        .call_method1(intern!(py, "startswith"), (CATALOG_PREFIX,))?;
    if let Some(prior) = entries.get_item(ability.getattr(ability_id)?)? {
        let prior = prior.cast_into::<PyTuple>()?;
        if prior.get_item(0)?.ne(&ability)? {
            let prior_carrier = prior.get_item(1)?;
            if prior_carrier.is_truthy()? && !carrier.is_truthy()? {
                return entries.set_item(ability.getattr(ability_id)?, (ability, false));
            }
            if carrier.is_truthy()? && !prior_carrier.is_truthy()? {
                return Ok(());
            }
            return Err(conflicting_ability(&ability.getattr(ability_id)?)?);
        }
    }
    // Equal definitions still take the later program's carrier status.
    entries.set_item(ability.getattr(ability_id)?, (ability, carrier))
}

fn conflicting_ability(ability_id: &Bound<'_, PyAny>) -> PyResult<PyErr> {
    let py = ability_id.py();
    let empty = intern!(py, "");
    // The prior Python f-string used the format protocol, including Unicode
    // strings that cannot be represented in a Rust str. Both arguments are
    // alive here, and CPython transfers the formatted result on success.
    let label = unsafe {
        Bound::from_owned_ptr_or_err(
            py,
            pyo3::ffi::PyObject_Format(ability_id.as_ptr(), empty.as_ptr()),
        )?
    };
    let message = intern!(py, "Conflicting compiled ability ")
        .call_method1(intern!(py, "__add__"), (label,))?;
    Ok(PyValueError::new_err(message.unbind()))
}
