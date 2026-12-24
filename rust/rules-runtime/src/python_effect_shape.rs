//! Observe exact decoded effect containers without executing their contents.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyFrozenSet, PyList, PySet, PyString, PyTuple};
use pyo3::{IntoPyObjectExt, intern};

use crate::python_read_copy::is_exact_wire_scalar;

const MAX_NATIVE_DEPTH: usize = 64;

enum Node<'a, 'py> {
    Mapping(&'a Bound<'py, PyDict>),
    List(&'a Bound<'py, PyList>),
    Tuple(&'a Bound<'py, PyTuple>),
    Scalar,
    Unsupported,
}

fn node<'a, 'py>(value: &'a Bound<'py, PyAny>) -> Node<'a, 'py> {
    if let Ok(dict) = value.cast_exact::<PyDict>() {
        // A builtin dict can still execute custom equality on a key collision.
        if dict
            .iter()
            .all(|(key, _)| key.is_exact_instance_of::<PyString>())
        {
            Node::Mapping(dict)
        } else {
            Node::Unsupported
        }
    } else if let Ok(list) = value.cast_exact::<PyList>() {
        Node::List(list)
    } else if let Ok(tuple) = value.cast_exact::<PyTuple>() {
        Node::Tuple(tuple)
    } else if is_exact_wire_scalar(value) {
        Node::Scalar
    } else {
        Node::Unsupported
    }
}

fn first_match<'py>(
    children: impl Iterator<Item = Bound<'py, PyAny>>,
    mut visit: impl FnMut(Bound<'py, PyAny>) -> PyResult<Option<bool>>,
) -> PyResult<Option<bool>> {
    for child in children {
        match visit(child)? {
            Some(false) => (),
            result => return Ok(result),
        }
    }
    Ok(Some(false))
}

impl<'py> Node<'_, 'py> {
    fn visit_children(
        &self,
        visit: impl FnMut(Bound<'py, PyAny>) -> PyResult<Option<bool>>,
    ) -> PyResult<Option<bool>> {
        match self {
            Self::Mapping(dict) => first_match(dict.iter().map(|(_, value)| value), visit),
            Self::List(list) => first_match(list.iter(), visit),
            Self::Tuple(tuple) => first_match(tuple.iter(), visit),
            Self::Scalar => Ok(Some(false)),
            Self::Unsupported => Ok(None),
        }
    }
}

#[pyclass(frozen)]
pub struct DecodedEffectShape {
    #[pyo3(get)]
    source: Py<PyAny>,
    #[pyo3(get)]
    effects: Py<PyTuple>,
    #[pyo3(get)]
    keys: Py<PyFrozenSet>,
}

fn shape_key<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    let py = value.py();
    if let Ok(tuple) = value.cast_exact::<PyTuple>() {
        // Validators build fresh wrapper tuples over the same ordered inputs.
        return Ok(PyTuple::new(py, tuple.iter().map(|child| child.as_ptr() as usize))?.into_any());
    }
    (value.as_ptr() as usize).into_bound_py_any(py)
}

fn read_builtin_shape<'py>(
    value: &Bound<'py, PyAny>,
    shapes: &Bound<'py, PyDict>,
    depth: usize,
) -> PyResult<Option<Bound<'py, DecodedEffectShape>>> {
    if depth == MAX_NATIVE_DEPTH {
        return Ok(None);
    }
    let key = shape_key(value)?;
    if let Some(existing) = shapes.get_item(&key)? {
        return Ok(existing.cast_into_exact::<DecodedEffectShape>().ok());
    }

    let py = value.py();
    let mut own_keys = Vec::new();
    let mut children = Vec::new();
    let mut has_parent_effect = false;
    if let Ok(dict) = value.cast_exact::<PyDict>() {
        own_keys.reserve(dict.len());
        // Single pass validates exact string keys and collects non-scalar children.
        for (dict_key, child) in dict.iter() {
            if !dict_key.is_exact_instance_of::<PyString>() {
                return Ok(None);
            }
            own_keys.push(dict_key);
            if !is_exact_wire_scalar(&child) {
                children.push(child);
            }
        }
        if let Some(operation) = dict.get_item(intern!(py, "op"))? {
            if operation.is_exact_instance_of::<PyString>() {
                if operation.is_truthy()? {
                    has_parent_effect = true;
                }
            } else if !is_exact_wire_scalar(&operation) {
                return Ok(None);
            }
        }
    } else if let Ok(list) = value.cast_exact::<PyList>() {
        for child in list.iter() {
            if !is_exact_wire_scalar(&child) {
                children.push(child);
            }
        }
    } else if let Ok(tuple) = value.cast_exact::<PyTuple>() {
        for child in tuple.iter() {
            if !is_exact_wire_scalar(&child) {
                children.push(child);
            }
        }
    } else {
        return Ok(None);
    }

    let mut child_shapes = Vec::with_capacity(children.len());
    let mut nonempty_effect_children = 0usize;
    let mut last_effect_child = 0usize;
    let mut nonempty_key_children = 0usize;
    let mut last_key_child = 0usize;
    for child in children {
        let Some(child_shape) = read_builtin_shape(&child, shapes, depth + 1)? else {
            return Ok(None);
        };
        let borrowed = child_shape.borrow();
        let idx = child_shapes.len();
        if !borrowed.effects.bind(py).is_empty() {
            nonempty_effect_children += 1;
            last_effect_child = idx;
        }
        if !borrowed.keys.bind(py).is_empty() {
            nonempty_key_children += 1;
            last_key_child = idx;
        }
        drop(borrowed);
        child_shapes.push(child_shape);
    }

    let effects: Py<PyTuple> = if !has_parent_effect && nonempty_effect_children == 0 {
        PyTuple::empty(py).unbind()
    } else if !has_parent_effect && nonempty_effect_children == 1 {
        child_shapes[last_effect_child]
            .borrow()
            .effects
            .clone_ref(py)
    } else {
        let mut combined = Vec::new();
        if has_parent_effect {
            combined.push(value.clone());
        }
        for child_shape in &child_shapes {
            let child_effects = child_shape.borrow();
            let tuple = child_effects.effects.bind(py);
            if !tuple.is_empty() {
                combined.extend(tuple.iter());
            }
        }
        PyTuple::new(py, combined)?.unbind()
    };

    let keys: Py<PyFrozenSet> = if own_keys.is_empty() {
        if nonempty_key_children == 0 {
            PyFrozenSet::empty(py)?.unbind()
        } else if nonempty_key_children == 1 {
            child_shapes[last_key_child].borrow().keys.clone_ref(py)
        } else {
            let merged = PySet::empty(py)?;
            for child_shape in &child_shapes {
                let child_keys = child_shape.borrow();
                for item in child_keys.keys.bind(py).iter() {
                    merged.add(item)?;
                }
            }
            PyFrozenSet::new(py, merged.iter())?.unbind()
        }
    } else if nonempty_key_children == 0 {
        PyFrozenSet::new(py, own_keys.iter())?.unbind()
    } else {
        let merged = PySet::empty(py)?;
        for own_key in &own_keys {
            merged.add(own_key)?;
        }
        for child_shape in &child_shapes {
            let child_keys = child_shape.borrow();
            for item in child_keys.keys.bind(py).iter() {
                merged.add(item)?;
            }
        }
        PyFrozenSet::new(py, merged.iter())?.unbind()
    };

    // Keep Python objects alive for the whole identity-keyed scope. Aliases
    // remain distinct occurrences in the output even when their scan is shared.
    let shape = Bound::new(
        py,
        DecodedEffectShape {
            source: value.clone().unbind(),
            effects,
            keys,
        },
    )?;
    shapes.set_item(key, &shape)?;
    Ok(Some(shape))
}

#[pyfunction]
pub fn read_decoded_effect_shape<'py>(
    value: &Bound<'py, PyAny>,
    shapes: &Bound<'py, PyDict>,
) -> PyResult<Option<Bound<'py, DecodedEffectShape>>> {
    if !shapes.is_exact_instance_of::<PyDict>() {
        return Ok(None);
    }
    read_builtin_shape(value, shapes, 0)
}

fn contains_builtin<'py>(
    value: &Bound<'py, PyAny>,
    needle: &Bound<'py, PyString>,
    match_kind: bool,
    depth: usize,
) -> PyResult<Option<bool>> {
    if depth == MAX_NATIVE_DEPTH {
        return Ok(None);
    }
    let input = node(value);
    if let Node::Mapping(dict) = &input {
        if match_kind {
            if let Some(kind) = dict.get_item(intern!(value.py(), "kind"))? {
                if kind.is_exact_instance_of::<PyString>() {
                    if kind.eq(needle)? {
                        return Ok(Some(true));
                    }
                } else if !is_exact_wire_scalar(&kind) {
                    return Ok(None);
                }
            }
        } else if dict.contains(needle)? {
            return Ok(Some(true));
        }
    }
    input.visit_children(|child| contains_builtin(&child, needle, match_kind, depth + 1))
}

#[pyfunction]
pub fn contains_effect_shape<'py>(
    value: &Bound<'py, PyAny>,
    needle: &Bound<'py, PyAny>,
    match_kind: bool,
) -> PyResult<Option<bool>> {
    let Ok(needle) = needle.cast_exact::<PyString>() else {
        return Ok(None);
    };
    contains_builtin(value, needle, match_kind, 0)
}
