//! Observe exact decoded effect containers without executing their contents.

use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyFrozenSet, PyInt, PyList, PySet, PyString, PyTuple};
use pyo3::{IntoPyObjectExt, intern};

const MAX_NATIVE_DEPTH: usize = 64;

enum Node<'a, 'py> {
    Mapping(&'a Bound<'py, PyDict>),
    List(&'a Bound<'py, PyList>),
    Tuple(&'a Bound<'py, PyTuple>),
    Scalar,
    Unsupported,
}

fn is_scalar(value: &Bound<'_, PyAny>) -> bool {
    value.is_none()
        || value.is_exact_instance_of::<PyString>()
        || value.is_exact_instance_of::<PyBool>()
        || value.is_exact_instance_of::<PyInt>()
        || value.is_exact_instance_of::<PyFloat>()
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
    } else if is_scalar(value) {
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
    let input = node(value);
    if matches!(&input, Node::Unsupported | Node::Scalar) {
        return Ok(None);
    }
    let keys = PySet::empty(py)?;
    let mut effects = Vec::new();
    if let Node::Mapping(dict) = &input {
        if let Some(operation) = dict.get_item(intern!(py, "op"))? {
            if operation.is_exact_instance_of::<PyString>() {
                if operation.is_truthy()? {
                    effects.push(value.clone());
                }
            } else if !is_scalar(&operation) {
                return Ok(None);
            }
        }
        keys.call_method1(intern!(py, "update"), (*dict,))?;
    }
    if input
        .visit_children(|child| {
            if is_scalar(&child) {
                return Ok(Some(false));
            }
            let Some(child_shape) = read_builtin_shape(&child, shapes, depth + 1)? else {
                return Ok(None);
            };
            let child_shape = child_shape.borrow();
            effects.extend(child_shape.effects.bind(py).iter());
            keys.call_method1(intern!(py, "update"), (child_shape.keys.bind(py),))?;
            Ok(Some(false))
        })?
        .is_none()
    {
        return Ok(None);
    }
    // Keep Python objects alive for the whole identity-keyed scope. Aliases
    // remain distinct occurrences in the output even when their scan is shared.
    let shape = Bound::new(
        py,
        DecodedEffectShape {
            source: value.clone().unbind(),
            effects: PyTuple::new(py, effects)?.unbind(),
            keys: PyFrozenSet::new(py, keys.iter())?.unbind(),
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
                } else if !is_scalar(&kind) {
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
