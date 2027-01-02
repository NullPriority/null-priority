//! Emit the two public activation cost formats from the Python owner's field table.

use pyo3::exceptions::PyNameError;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString, PyTuple};

#[pyfunction]
pub fn wire_activation_cost_choice<'py>(
    choice: &Bound<'py, PyAny>,
    layout: &Bound<'py, PyTuple>,
    compact: bool,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = choice.py();
    let index = usize::from(compact);
    let result = PyDict::new(py);
    for field in layout.get_item(0)?.cast_into::<PyTuple>()?.iter() {
        let field = field.cast_into::<PyTuple>()?;
        let name = field.get_item(0)?.cast_into::<PyString>()?;
        result.set_item(field.get_item(index)?, choice.getattr(&name)?)?;
    }

    let card_type = layout.get_item(1)?.cast_into::<PyTuple>()?;
    let name = card_type.get_item(0)?.cast_into::<PyString>()?;
    if !compact || choice.getattr(&name)?.is_truthy()? {
        result.set_item(card_type.get_item(index)?, choice.getattr(&name)?)?;
    }

    let another = layout.get_item(2)?.cast_into::<PyTuple>()?;
    let name = another.get_item(0)?.cast_into::<PyString>()?;
    let value = choice.getattr(&name)?;
    if !compact {
        result.set_item(name, value)?;
    } else if value.is_truthy()? {
        result.set_item(another.get_item(1)?, 1)?;
    }

    for field in layout.get_item(3)?.cast_into::<PyTuple>()?.iter() {
        let field = field.cast_into::<PyTuple>()?;
        let name = field.get_item(0)?.cast_into::<PyString>()?;
        if choice.getattr(&name)?.is_none() {
            continue;
        }
        let value = if field.get_item(2)?.is_truthy()? {
            // Resolve the existing thaw owner at the same point as the Python
            // method, including after an earlier custom callback or slot read.
            let thaw = namespace
                .get_item(intern!(py, "thaw_value"))?
                .ok_or_else(|| PyNameError::new_err("name 'thaw_value' is not defined"))?;
            thaw.call1((choice.getattr(&name)?,))?
        } else {
            choice.getattr(&name)?
        };
        result.set_item(field.get_item(index)?, value)?;
    }
    Ok(result)
}
