//! Ordered inputs for the existing marshal-v2 semantic snapshot key.

use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList, PyString, PyTuple, PyType};

use crate::python_read_copy::is_exact_wire_scalar;

struct RowLayout<'py> {
    model: Bound<'py, PyType>,
    fields: Vec<Bound<'py, PyString>>,
}

impl<'py> RowLayout<'py> {
    fn read(layout: Bound<'py, PyAny>) -> Option<Self> {
        let layout = layout.cast_into_exact::<PyTuple>().ok()?;
        if layout.len() != 2 {
            return None;
        }
        let model = layout.get_item(0).ok()?.cast_into::<PyType>().ok()?;
        let fields = layout
            .get_item(1)
            .ok()?
            .cast_into_exact::<PyTuple>()
            .ok()?
            .iter()
            .map(|field| field.cast_into_exact::<PyString>().ok())
            .collect::<Option<Vec<_>>>()?;
        Some(Self { model, fields })
    }

    fn values(&self, instance: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyTuple>>> {
        if !instance.get_type().is(&self.model) {
            return Ok(None);
        }
        let values = self
            .fields
            .iter()
            .map(|field| instance.getattr(field))
            .collect::<PyResult<Vec<_>>>()?;
        PyTuple::new(instance.py(), values).map(Some)
    }
}

#[pyfunction]
pub fn prepare_semantic_snapshot_rows<'py>(
    programs: &Bound<'py, PyAny>,
    cards: &Bound<'py, PyAny>,
    layouts: &Bound<'py, PyTuple>,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    if !layouts.is_exact_instance_of::<PyTuple>() {
        return Ok(None);
    }
    let (Ok(programs), Ok(cards)) = (
        programs.cast_exact::<PyList>(),
        cards.cast_exact::<PyList>(),
    ) else {
        return Ok(None);
    };
    let mut layouts = layouts.iter().map(RowLayout::read);
    let (Some(Some(ability)), Some(Some(card)), Some(Some(face)), None) = (
        layouts.next(),
        layouts.next(),
        layouts.next(),
        layouts.next(),
    ) else {
        return Ok(None);
    };
    let py = programs.py();
    let mut program_rows = Vec::with_capacity(programs.len());
    for row in programs.iter() {
        let Ok(row) = row.cast_into_exact::<PyTuple>() else {
            return Ok(None);
        };
        if row.len() != 2 {
            return Ok(None);
        }
        let Some(values) = ability.values(&row.get_item(1)?)? else {
            return Ok(None);
        };
        program_rows.push(PyTuple::new(py, [row.get_item(0)?, values.into_any()])?);
    }
    let mut card_rows = Vec::with_capacity(cards.len());
    for instance in cards.iter() {
        let Some(values) = card.values(&instance)? else {
            return Ok(None);
        };
        let faces = instance.getattr(intern!(py, "faces"))?;
        let Ok(faces) = faces.cast_into_exact::<PyTuple>() else {
            return Ok(None);
        };
        let mut face_rows = Vec::with_capacity(faces.len());
        for item in faces.iter() {
            let Some(values) = face.values(&item)? else {
                return Ok(None);
            };
            face_rows.push(values);
        }
        let abilities = instance.getattr(intern!(py, "abilities"))?;
        let Ok(abilities) = abilities.cast_into_exact::<PyTuple>() else {
            return Ok(None);
        };
        let mut card_abilities = Vec::with_capacity(abilities.len());
        for program in abilities.iter() {
            let Some(values) = ability.values(&program)? else {
                return Ok(None);
            };
            card_abilities.push(values);
        }
        card_rows.push(PyTuple::new(
            py,
            [
                values,
                PyTuple::new(py, face_rows)?,
                PyTuple::new(py, card_abilities)?,
            ],
        )?);
    }
    PyTuple::new(
        py,
        [
            PyTuple::new(py, program_rows)?,
            PyTuple::new(py, card_rows)?,
        ],
    )
    .map(Some)
}

enum SnapshotCell {
    Scalar(Py<PyAny>),
    Tuple(Vec<Self>),
    List(Vec<Self>),
    Dict(Vec<(Py<PyString>, Self)>),
}

impl SnapshotCell {
    fn capture(value: &Bound<'_, PyAny>, budget: &mut usize, depth: u8) -> Option<Self> {
        *budget = budget.checked_sub(1)?;
        if depth == 64 {
            return None;
        }
        if is_exact_wire_scalar(value) || value.is_exact_instance_of::<PyBytes>() {
            return Some(Self::Scalar(value.clone().unbind()));
        }
        if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            return tuple
                .iter()
                .map(|v| Self::capture(&v, budget, depth + 1))
                .collect::<Option<_>>()
                .map(Self::Tuple);
        }
        if let Ok(list) = value.cast_exact::<PyList>() {
            return list
                .iter()
                .map(|v| Self::capture(&v, budget, depth + 1))
                .collect::<Option<_>>()
                .map(Self::List);
        }
        value
            .cast_exact::<PyDict>()
            .ok()?
            .iter()
            .map(|(key, v)| {
                Some((
                    key.cast_into_exact::<PyString>().ok()?.unbind(),
                    Self::capture(&v, budget, depth + 1)?,
                ))
            })
            .collect::<Option<_>>()
            .map(Self::Dict)
    }

    fn matches(&self, value: &Bound<'_, PyAny>) -> bool {
        match self {
            Self::Scalar(previous) => previous.as_ptr() == value.as_ptr(),
            Self::Tuple(rows) => value.cast_exact::<PyTuple>().is_ok_and(|tuple| {
                rows.len() == tuple.len()
                    && rows
                        .iter()
                        .zip(tuple.iter())
                        .all(|(old, new)| old.matches(&new))
            }),
            Self::List(rows) => value.cast_exact::<PyList>().is_ok_and(|list| {
                rows.len() == list.len()
                    && rows
                        .iter()
                        .zip(list.iter())
                        .all(|(old, new)| old.matches(&new))
            }),
            Self::Dict(rows) => value.cast_exact::<PyDict>().is_ok_and(|dict| {
                rows.len() == dict.len()
                    && rows
                        .iter()
                        .zip(dict.iter())
                        .all(|((old_key, old), (key, new))| {
                            old_key.as_ptr() == key.as_ptr() && old.matches(&new)
                        })
            }),
        }
    }
}

/// Detached evidence for reuse of one saved rules document. Mutable
/// containers are revisited on every check; only immutable leaves are held.
#[pyclass(frozen)]
pub struct SemanticSnapshotProof(SnapshotCell);

#[pymethods]
impl SemanticSnapshotProof {
    #[staticmethod]
    fn capture(rows: &Bound<'_, PyTuple>) -> Option<Self> {
        SnapshotCell::capture(rows.as_any(), &mut 131072, 0).map(Self)
    }

    fn matches(&self, rows: &Bound<'_, PyTuple>) -> bool {
        self.0.matches(rows.as_any())
    }

    fn __deepcopy__<'py>(slf: Bound<'py, Self>, _memo: &Bound<'py, PyAny>) -> Bound<'py, Self> {
        slf
    }
}
