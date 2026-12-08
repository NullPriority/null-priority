//! Ordered, detached wire values for compiled combat declarations.

use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyString, PyTuple, PyType};

fn predicate_arrays<'py>(py: Python<'py>) -> [&'py Bound<'py, PyString>; 10] {
    [
        intern!(py, "types_any"),
        intern!(py, "types_none"),
        intern!(py, "supertypes_any"),
        intern!(py, "supertypes_none"),
        intern!(py, "subtypes_any"),
        intern!(py, "subtypes_none"),
        intern!(py, "colors_any"),
        intern!(py, "colors_none"),
        intern!(py, "keywords_any"),
        intern!(py, "keywords_none"),
    ]
}

fn list_value<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyList>> {
    if let Ok(tuple) = value.cast_exact::<PyTuple>() {
        return Ok(tuple.to_list());
    }
    if let Ok(list) = value.cast_exact::<PyList>() {
        return Ok(list.get_slice(0, list.len()));
    }
    value
        .py()
        .get_type::<PyList>()
        .call1((value,))?
        .cast_into()
        .map_err(Into::into)
}

fn optional_child_wire<'py>(
    owner: &Bound<'py, PyAny>,
    field: &Bound<'py, PyString>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = owner.py();
    if owner.getattr(field)?.is_truthy()? {
        // Keep the original second lookup for a truthy, customizable child.
        owner.getattr(field)?.call_method0(intern!(py, "to_dict"))
    } else {
        Ok(py.None().into_bound(py))
    }
}

#[pyfunction]
pub fn wire_declaration_predicate<'py>(
    predicate: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = predicate.py();
    let wire = PyDict::new(py);
    for field in predicate_arrays(py) {
        wire.set_item(field, list_value(&predicate.getattr(field)?)?)?;
    }
    for field in [intern!(py, "token"), intern!(py, "goaded")] {
        wire.set_item(field, predicate.getattr(field)?)?;
    }
    let stat = intern!(py, "stat");
    wire.set_item(stat, optional_child_wire(predicate, stat)?)?;
    let additional = intern!(py, "additional_stats");
    let stats = PyList::empty(py);
    for item in predicate.getattr(additional)?.try_iter()? {
        stats.append(item?.call_method0(intern!(py, "to_dict"))?)?;
    }
    wire.set_item(additional, stats)?;
    for field in [
        intern!(py, "tapped"),
        intern!(py, "enchanted"),
        intern!(py, "has_any_counter"),
    ] {
        wire.set_item(field, predicate.getattr(field)?)?;
    }
    let even = intern!(py, "mana_value_even");
    if predicate.getattr(even)?.is_truthy()? {
        wire.set_item(even, true)?;
    }
    Ok(wire)
}

#[pyfunction]
pub fn wire_declaration_restriction<'py>(
    restriction: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = restriction.py();
    let wire = PyDict::new(py);
    let template_id = intern!(py, "template_id");
    wire.set_item(template_id, restriction.getattr(template_id)?)?;
    let declarations = intern!(py, "declarations");
    wire.set_item(
        declarations,
        list_value(&restriction.getattr(declarations)?)?,
    )?;
    for field in [
        intern!(py, "scope"),
        intern!(py, "mode"),
        intern!(py, "count"),
    ] {
        wire.set_item(field, restriction.getattr(field)?)?;
    }
    for field in [
        intern!(py, "subject"),
        intern!(py, "opposing"),
        intern!(py, "matching"),
    ] {
        wire.set_item(
            field,
            restriction
                .getattr(field)?
                .call_method0(intern!(py, "to_dict"))?,
        )?;
    }
    let condition = intern!(py, "condition");
    wire.set_item(condition, optional_child_wire(restriction, condition)?)?;
    for field in [
        intern!(py, "applies_when_condition"),
        intern!(py, "option_relation"),
        intern!(py, "includes_planeswalkers"),
    ] {
        wire.set_item(field, restriction.getattr(field)?)?;
    }
    Ok(wire)
}

pub(crate) fn declaration_wire_can_be_reused(
    restriction: &Bound<'_, PyAny>,
    predicate_type: &Bound<'_, PyType>,
) -> bool {
    // The caller has already checked both models' slot and method identities.
    // Exact tuple traversal cannot call custom sequence or truthiness hooks.
    fn check(restriction: &Bound<'_, PyAny>, predicate_type: &Bound<'_, PyType>) -> PyResult<bool> {
        let py = restriction.py();
        if !restriction.getattr(intern!(py, "condition"))?.is_none()
            || !restriction
                .getattr(intern!(py, "declarations"))?
                .is_exact_instance_of::<PyTuple>()
        {
            return Ok(false);
        }
        for field in [
            intern!(py, "subject"),
            intern!(py, "opposing"),
            intern!(py, "matching"),
        ] {
            let predicate = restriction.getattr(field)?;
            if !predicate.get_type().is(predicate_type)
                || !predicate.getattr(intern!(py, "stat"))?.is_none()
                || !predicate
                    .getattr(intern!(py, "additional_stats"))?
                    .cast_exact::<PyTuple>()
                    .is_ok_and(|stats| stats.is_empty())
                || !predicate
                    .getattr(intern!(py, "mana_value_even"))?
                    .is_exact_instance_of::<PyBool>()
            {
                return Ok(false);
            }
            for array in predicate_arrays(py) {
                if !predicate.getattr(array)?.is_exact_instance_of::<PyTuple>() {
                    return Ok(false);
                }
            }
        }
        Ok(true)
    }
    check(restriction, predicate_type).unwrap_or(false)
}
