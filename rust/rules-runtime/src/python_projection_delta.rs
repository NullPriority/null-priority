use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple};
use pyo3::{intern, prelude::*};

use crate::projection_delta::{self, DiffTree, Operation, PatchTree, Shape, Slot, Tree};
use crate::python_read_copy::copy_characteristic_read;

fn display_scalar(value: &Bound<'_, PyAny>) -> bool {
    value.is_none()
        || value.is_exact_instance_of::<PyString>()
        || value.is_exact_instance_of::<PyInt>()
        || value.is_exact_instance_of::<PyFloat>()
        || value.is_exact_instance_of::<PyBool>()
}

fn display_list<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyList>> {
    if value.is_none() {
        return Some(PyList::empty(value.py()));
    }
    if let Ok(list) = value.cast_exact::<PyList>() {
        return list
            .iter()
            .all(|item| display_scalar(&item))
            .then(|| list.get_slice(0, list.len()));
    }
    let tuple = value.cast_exact::<PyTuple>().ok()?;
    tuple
        .iter()
        .all(|item| display_scalar(&item))
        .then(|| tuple.to_list())
}

#[pyfunction]
pub fn merge_projected_card_display<'py>(
    display: &Bound<'py, PyDict>,
    evaluation: &Bound<'py, PyAny>,
    fields: &Bound<'py, PyTuple>,
) -> PyResult<bool> {
    let Ok(evaluation) = evaluation.cast_exact::<PyDict>() else {
        return Ok(false);
    };
    // Speculative reads must not trigger equality on custom dictionary keys.
    if !display.is_exact_instance_of::<PyDict>()
        || !display
            .iter()
            .chain(evaluation.iter())
            .all(|(key, _)| key.is_exact_instance_of::<PyString>())
    {
        return Ok(false);
    }
    let py = display.py();
    let missing = py.None().into_bound(py);
    let mut override_printed = false;
    let mut updates = Vec::with_capacity(fields.len());
    for row in fields.iter() {
        let (name, key, required) =
            row.extract::<(Bound<'py, PyString>, Bound<'py, PyString>, bool)>()?;
        let field_name = name.to_str()?;
        let Some(printed) = display.get_item(&key)? else {
            return Ok(false);
        };
        let current = match evaluation.get_item(&name)? {
            Some(value) => value,
            None if required => return Ok(false),
            None => missing.clone(),
        };
        let next = if field_name == "keywords" {
            let Some(next) = display_list(&current) else {
                return Ok(false);
            };
            let Ok(printed) = printed.cast_exact::<PyList>() else {
                return Ok(false);
            };
            if !printed.iter().all(|item| display_scalar(&item)) {
                return Ok(false);
            }
            next.into_any()
        } else {
            if !display_scalar(&printed) || !display_scalar(&current) {
                return Ok(false);
            }
            if field_name == "oracle_text" {
                let replacement = evaluation
                    .get_item(intern!(py, "display_oracle_text"))?
                    .unwrap_or_else(|| current.clone());
                if !display_scalar(&replacement) {
                    return Ok(false);
                }
                replacement
            } else {
                current.clone()
            }
        };
        override_printed = override_printed || current.ne(&printed)?;
        updates.push((key, next));
    }
    let colors = evaluation
        .get_item(intern!(py, "colors"))?
        .unwrap_or(missing);
    let Some(colors) = display_list(&colors) else {
        return Ok(false);
    };
    // Update only after the entire supported shape has been checked. Replacing
    // existing entries preserves their original position in the public wire.
    for (key, value) in updates {
        display.set_item(key, value)?;
    }
    display.set_item(intern!(py, "colors"), colors)?;
    display.set_item(intern!(py, "_characteristic_override"), override_printed)?;
    Ok(true)
}

struct PythonTree<'py> {
    py: Python<'py>,
    projected_snapshot: bool,
}

impl<'py> Tree for PythonTree<'py> {
    type Value = Bound<'py, PyAny>;

    fn shape(&self, value: &Self::Value) -> Option<Shape> {
        if let Ok(array) = value.cast_exact::<PyList>() {
            Some(Shape::Array(array.len()))
        } else if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            Some(Shape::Tuple(tuple.len()))
        } else if value.is_exact_instance_of::<PyDict>() {
            Some(Shape::Object)
        } else if value.is_none()
            || value.is_exact_instance_of::<PyBool>()
            || value.is_exact_instance_of::<PyInt>()
            || value.is_exact_instance_of::<PyString>()
            || value
                .cast_exact::<PyFloat>()
                .is_ok_and(|number| number.value().is_finite())
        {
            Some(Shape::Scalar)
        } else {
            None
        }
    }

    fn child(&self, value: &Self::Value, slot: Slot<'_>) -> Option<Self::Value> {
        match slot {
            Slot::Index(index) => {
                if let Ok(array) = value.cast_exact::<PyList>() {
                    array.get_item(index).ok()
                } else {
                    value.cast_exact::<PyTuple>().ok()?.get_item(index).ok()
                }
            }
            Slot::Key(key) => value.cast_exact::<PyDict>().ok()?.get_item(key).ok()?,
        }
    }
}

impl DiffTree for PythonTree<'_> {
    fn keys(&self, value: &Self::Value) -> Option<Vec<String>> {
        value
            .cast_exact::<PyDict>()
            .ok()?
            .iter()
            .map(|(key, _)| Some(key.cast_exact::<PyString>().ok()?.to_str().ok()?.to_owned()))
            .collect()
    }

    fn identical(&self, old: &Self::Value, new: &Self::Value) -> bool {
        old.is(new)
    }

    fn scalar_equal(&self, old: &Self::Value, new: &Self::Value) -> Option<bool> {
        old.eq(new).ok()
    }

    fn identity(&self, value: &Self::Value) -> Option<Option<String>> {
        match value.cast_exact::<PyString>() {
            Ok(text) => Some(Some(text.to_str().ok()?.to_owned())),
            Err(_) => Some(None),
        }
    }

    fn container_equal(&self, old: &Self::Value, new: &Self::Value) -> Option<bool> {
        // The projection producer builds trees of builtin data. Reuse CPython's
        // bulk equality for those containers without visiting each field over FFI.
        self.projected_snapshot.then(|| old.eq(new).ok()).flatten()
    }
}

impl PatchTree for PythonTree<'_> {
    fn null(&self) -> Self::Value {
        self.py.None().into_bound(self.py)
    }

    fn detach(&self, value: &Self::Value) -> Option<Self::Value> {
        copy_characteristic_read(value, true).ok()?
    }

    fn edit(
        &self,
        parent: &mut Self::Value,
        slot: Slot<'_>,
        operation: Operation,
        value: Option<Self::Value>,
    ) -> Option<()> {
        match slot {
            Slot::Index(index) => {
                let array = parent.cast_exact::<PyList>().ok()?;
                match operation {
                    Operation::Add => array
                        .insert(index, value.unwrap_or_else(|| self.null()))
                        .ok()?,
                    Operation::Remove => array.del_item(index).ok()?,
                    Operation::Replace => array
                        .set_item(index, value.unwrap_or_else(|| self.null()))
                        .ok()?,
                }
            }
            Slot::Key(key) => {
                let object = parent.cast_exact::<PyDict>().ok()?;
                match operation {
                    Operation::Remove => object.del_item(key).ok()?,
                    Operation::Add | Operation::Replace => {
                        if operation == Operation::Replace && !object.contains(key).ok()? {
                            return None;
                        }
                        object
                            .set_item(key, value.unwrap_or_else(|| self.null()))
                            .ok()?;
                    }
                }
            }
        }
        Some(())
    }
}

#[pyfunction]
#[pyo3(signature = (old, new, path, *, projected_snapshot=false))]
pub fn diff_projection<'py>(
    old: &Bound<'py, PyAny>,
    new: Bound<'py, PyAny>,
    path: &str,
    projected_snapshot: bool,
) -> Option<Bound<'py, PyList>> {
    let py = old.py();
    let tree = PythonTree {
        py,
        projected_snapshot,
    };
    let edits = projection_delta::diff(&tree, old, new, path)?;
    let output = PyList::empty(py);
    for edit in edits {
        let row = PyDict::new(py);
        row.set_item("op", edit.operation.name()).ok()?;
        row.set_item("path", edit.path).ok()?;
        if let Some(value) = edit.value {
            row.set_item("value", tree.detach(&value)?).ok()?;
        }
        output.append(row).ok()?;
    }
    Some(output)
}

#[pyfunction]
pub fn patch_projection<'py>(
    document: &Bound<'py, PyAny>,
    operations: &Bound<'py, PyAny>,
) -> Option<(Bound<'py, PyAny>,)> {
    let rows: Vec<_> = if let Ok(array) = operations.cast_exact::<PyList>() {
        array.iter().collect()
    } else {
        operations.cast_exact::<PyTuple>().ok()?.iter().collect()
    };
    let tree = PythonTree {
        py: document.py(),
        projected_snapshot: false,
    };
    let mut result = tree.detach(document)?;
    for raw in rows {
        let raw = raw.cast_exact::<PyDict>().ok()?;
        if !raw
            .iter()
            .all(|(key, _)| key.is_exact_instance_of::<PyString>())
        {
            return None;
        }
        let operation = raw.get_item("op").ok()??;
        let operation = Operation::parse(operation.cast_exact::<PyString>().ok()?.to_str().ok()?)?;
        let path = raw.get_item("path").ok()??;
        let path = path.cast_exact::<PyString>().ok()?.to_str().ok()?;
        projection_delta::apply(
            &tree,
            &mut result,
            operation,
            path,
            raw.get_item("value").ok()?.as_ref(),
        )?;
    }
    Some((result,))
}

#[pyfunction]
pub fn projected_oracle_prefixes<'py>(views: &Bound<'py, PyTuple>) -> Option<Bound<'py, PySet>> {
    let prefixes = PySet::empty(views.py()).ok()?;
    for view in views.iter() {
        collect_oracle_prefixes(&view, &prefixes, 0)?;
    }
    Some(prefixes)
}

fn collect_oracle_prefixes<'py>(
    value: &Bound<'py, PyAny>,
    prefixes: &Bound<'py, PySet>,
    depth: usize,
) -> Option<()> {
    if depth >= projection_delta::MAX_DEPTH {
        return None;
    }
    // Subclass iteration and lookup belong to the general Python reader.
    if value.is_instance_of::<PyDict>() {
        let object = value.cast_exact::<PyDict>().ok()?;
        // Reading exact keys from the table invokes no custom comparisons.
        for (key, child) in object.iter() {
            if key.cast_exact::<PyString>().ok()?.to_str().ok()? == "cid" && !child.is_none() {
                let prefix = child.cast_exact::<PyString>().ok()?;
                if !prefix.to_str().ok()?.is_empty() {
                    prefixes.add(prefix).ok()?;
                }
            }
            collect_oracle_prefixes(&child, prefixes, depth + 1)?;
        }
    } else if value.is_instance_of::<PyList>() {
        let array = value.cast_exact::<PyList>().ok()?;
        for child in array.iter() {
            collect_oracle_prefixes(&child, prefixes, depth + 1)?;
        }
    }
    Some(())
}
