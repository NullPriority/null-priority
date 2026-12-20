//! Exact mandatory and optional spare-one choices preceding public destruction.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList};

type Object<'py> = Bound<'py, PyAny>;
const FIELD: &str = "spare_creature_or_planeswalker_before_destruction";
const LEGACY_TYPES: &[&str] = &["creature", "planeswalker"];
const CREATURE_TYPES: &[&str] = &["creature"];

#[pyfunction]
fn native_spare_destruction_text(normalized: &str) -> Option<i64> {
    if normalized == "choose up to one creature. destroy the rest." {
        return Some(2);
    }
    let subject = normalized.strip_prefix("choose a ")?;
    let tail = ["creature or planeswalker", "planeswalker or creature"]
        .into_iter()
        .find_map(|form| subject.strip_prefix(form))?;
    let result = tail
        .strip_prefix(", then ")
        .or_else(|| tail.strip_prefix(". "))?;
    if matches!(
        result,
        "destroy all other creatures and planeswalkers."
            | "destroy all other planeswalkers and creatures."
    ) {
        return Some(1);
    }
    None
}

fn scope(version: i64) -> PyResult<(i64, &'static [&'static str], &'static str)> {
    match version {
        1 => Ok((
            1,
            LEGACY_TYPES,
            "Choose a creature or planeswalker to spare.",
        )),
        2 => Ok((0, CREATURE_TYPES, "Choose up to one creature to spare.")),
        _ => Err(PyValueError::new_err(
            "A spare-one destruction choice has an unsupported version",
        )),
    }
}

#[pyfunction]
fn native_spare_destruction_effect(py: Python<'_>, version: i64) -> PyResult<Bound<'_, PyDict>> {
    let (minimum, types, prompt) = scope(version)?;
    let selector = PyDict::new(py);
    selector.set_item("zones", PyList::new(py, ["battlefield"])?)?;
    selector.set_item("categories", PyList::new(py, ["permanent"])?)?;
    selector.set_item("types_any", PyList::new(py, types.iter().copied())?)?;
    let choice = PyDict::new(py);
    choice.set_item("op", "choose_objects")?;
    choice.set_item(FIELD, version)?;
    choice.set_item("selector", selector)?;
    choice.set_item("minimum", minimum)?;
    choice.set_item("maximum", 1i64)?;
    choice.set_item("prompt", prompt)?;
    Ok(choice)
}

#[pyfunction]
fn native_spare_destruction_scope(value: &Object<'_>) -> PyResult<(i64, Vec<&'static str>)> {
    let invalid = || {
        PyValueError::new_err(
            "The spare-one result needs its exact untargeted selection and destruction scope",
        )
    };
    let version = value.call_method1("get", (FIELD,))?;
    let code = version.extract::<i64>().map_err(|_| invalid())?;
    let (minimum, kinds, _) = scope(code)?;
    let min = value.call_method1("get", ("minimum",))?;
    let max = value.call_method1("get", ("maximum",))?;
    if !version.is_exact_instance_of::<PyInt>()
        || !min.is_exact_instance_of::<PyInt>()
        || !max.is_exact_instance_of::<PyInt>()
        || !value.eq(native_spare_destruction_effect(value.py(), code)?)?
    {
        return Err(invalid());
    }
    Ok((minimum, kinds.to_vec()))
}

#[pyfunction]
fn native_controlled_creature_shield_counter_text(text: &str) -> bool {
    text.eq_ignore_ascii_case("put a shield counter on a creature you control.")
}

#[pyfunction]
fn native_controlled_creature_fixed_counter(version: i64) -> Option<(&'static str, u8)> {
    match version {
        4 => Some(("vigilance", 1)),
        5 | 7 => Some(("+1/+1", 2)),
        6 => Some(("shield", 1)),
        8 => Some(("menace", 1)),
        _ => None,
    }
}

#[pyfunction]
fn native_optional_counter_then_stats(text: &str) -> bool {
    text == "you may put two +1/+1 counters on a creature you control. then all creatures get -4/-4 until end of turn."
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_optional_counter_then_stats,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_spare_destruction_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_spare_destruction_effect, module)?)?;
    module.add_function(wrap_pyfunction!(native_spare_destruction_scope, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_controlled_creature_shield_counter_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_controlled_creature_fixed_counter,
        module
    )?)?;
    Ok(())
}
