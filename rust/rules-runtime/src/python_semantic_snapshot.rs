//! Ordered inputs for the existing marshal-v2 semantic snapshot key.

use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString, PyTuple, PyType};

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
