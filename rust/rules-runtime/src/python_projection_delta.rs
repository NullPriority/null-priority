use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple};

use crate::projection_delta::{self, DiffTree, Operation, PatchTree, Shape, Slot, Tree};
use crate::python_read_copy::copy_characteristic_read;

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
