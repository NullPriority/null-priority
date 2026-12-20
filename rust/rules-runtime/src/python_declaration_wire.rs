//! Compiled combat declaration wire values and stat comparisons.

use pyo3::basic::CompareOp;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyString, PyTuple, PyType};
use pyo3::{IntoPyObjectExt, intern};

#[pyfunction]
pub fn is_source_controller_hand_size_attack_text(line: &str) -> bool {
    line == "creatures with power greater than the number of cards in your hand can't attack."
}

#[pyfunction]
pub fn declaration_stat_matches<'py>(
    comparison: &Bound<'py, PyAny>,
    engine: &Bound<'py, PyAny>,
    candidate: &Bound<'py, PyAny>,
    source: &Bound<'py, PyAny>,
) -> PyResult<bool> {
    let stat = comparison.getattr("stat")?;
    let operator_name = comparison.getattr("operator")?.extract::<String>()?;
    let operator = match operator_name.as_str() {
        "eq" => CompareOp::Eq,
        "lt" => CompareOp::Lt,
        "le" => CompareOp::Le,
        "gt" => CompareOp::Gt,
        "ge" => CompareOp::Ge,
        _ => {
            return Err(PyValueError::new_err(
                "Unknown declaration comparison operator",
            ));
        }
    };
    let numeric = |card: &Bound<'py, PyAny>| {
        engine.call_method1("_numeric_stat", (card.getattr("object_id")?, &stat))
    };
    let left = numeric(candidate)?;
    let value = comparison.getattr("value")?;
    let operand = comparison.getattr("operand")?.extract::<String>()?;
    let right = match operand.as_str() {
        "fixed" => value,
        "source" => numeric(source)?,
        "source_controller_hand_size"
            if stat.eq("power")? && operator_name == "gt" && value.is_none() =>
        {
            // Read only the public cardinality of the current controller's hand.
            let controller = source.getattr("controller")?;
            let player = engine
                .getattr("state")?
                .getattr("players")?
                .get_item(controller)?;
            let count = player.getattr("zones")?.get_item("hand")?.len()?;
            count.into_bound_py_any(engine.py())?
        }
        _ => {
            return Err(PyValueError::new_err(
                "Unknown declaration comparison operand",
            ));
        }
    };
    left.rich_compare(right, operator)?.is_truthy()
}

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
    let cant_transform = intern!(py, "cant_transform");
    if restriction.getattr(cant_transform)?.is_truthy()? {
        wire.set_item(cant_transform, true)?;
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
            || !restriction
                .getattr(intern!(py, "cant_transform"))?
                .is_exact_instance_of::<PyBool>()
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
