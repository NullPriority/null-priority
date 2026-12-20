use crate::object_query::matches_numeric;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyString, PyTuple, PyType};
use std::collections::HashSet;

#[pyfunction]
pub fn public_power_totals(
    rows: &Bound<'_, PyTuple>,
    row_type: &Bound<'_, PyType>,
) -> Option<(i64, usize)> {
    let mut total = 0i64;
    let mut distinct = HashSet::new();
    visit_creature_powers(rows, row_type, |_, value| {
        total = total.checked_add(value)?;
        distinct.insert(value);
        Some(())
    })?;
    Some((total, distinct.len()))
}

#[pyfunction]
pub fn greatest_power_positions(
    rows: &Bound<'_, PyTuple>,
    row_type: &Bound<'_, PyType>,
) -> Option<Vec<usize>> {
    let mut greatest = i64::MIN;
    let mut positions = Vec::new();
    visit_creature_powers(rows, row_type, |index, value| {
        if value > greatest {
            greatest = value;
            positions.clear();
        }
        if value == greatest {
            positions.push(index);
        }
        Some(())
    })?;
    Some(positions)
}

#[pyfunction]
#[pyo3(signature = (rows, row_type, controller, predicate, zone="battlefield"))]
pub fn numeric_creature_positions<'py>(
    rows: &Bound<'py, PyTuple>,
    row_type: &Bound<'py, PyType>,
    controller: Option<&str>,
    predicate: (u8, bool, i64),
    zone: &str,
) -> Option<Vec<usize>> {
    if !matches!(zone, "battlefield" | "library") {
        return None;
    }
    let py = rows.py();
    let power = intern!(py, "effective_power");
    let toughness = intern!(py, "effective_toughness");
    let mut positions = Vec::new();
    visit_creatures(rows, row_type, controller, zone, |index, row| {
        if matches_numeric(
            read_stat(row, power)?,
            read_stat(row, toughness)?,
            predicate,
        ) {
            positions.push(index);
        }
        Some(())
    })?;
    Some(positions)
}

fn read_stat(row: &Bound<'_, PyAny>, field: &Bound<'_, PyString>) -> Option<Option<i64>> {
    let value = row.getattr(field).ok()?;
    if value.is_none() {
        Some(None)
    } else {
        Some(Some(
            value.cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        ))
    }
}

fn visit_creature_powers<'py>(
    rows: &Bound<'py, PyTuple>,
    row_type: &Bound<'py, PyType>,
    mut visit: impl FnMut(usize, i64) -> Option<()>,
) -> Option<()> {
    let power = intern!(rows.py(), "effective_power");
    visit_creatures(rows, row_type, None, "battlefield", |index, row| {
        visit(index, read_stat(row, power)??)
    })
}

fn visit_creatures<'py>(
    rows: &Bound<'py, PyTuple>,
    row_type: &Bound<'py, PyType>,
    selected_controller: Option<&str>,
    selected_zone: &str,
    mut visit: impl FnMut(usize, &Bound<'py, PyAny>) -> Option<()>,
) -> Option<()> {
    let py = rows.py();
    let zone = intern!(py, "zone");
    let controller = intern!(py, "controller");
    let types = intern!(py, "types");
    let phased = intern!(py, "phased_out");
    let auxiliary = [
        intern!(py, "subtypes"),
        intern!(py, "supertypes"),
        intern!(py, "colors"),
        intern!(py, "keywords"),
    ];
    for (index, row) in rows.iter().enumerate() {
        if !row.get_type().is(row_type) {
            return None;
        }
        let controller = row.getattr(controller).ok()?;
        let controller = if controller.is_none() {
            None
        } else {
            Some(controller.cast_exact::<PyString>().ok()?.to_str().ok()?)
        };
        for name in auxiliary {
            let values = row.getattr(name).ok()?;
            if !values
                .cast_exact::<PyTuple>()
                .ok()?
                .iter()
                .all(|term| term.is_exact_instance_of::<PyString>())
            {
                return None;
            }
        }
        let observed_types = row.getattr(types).ok()?;
        let mut creature = false;
        for term in observed_types.cast_exact::<PyTuple>().ok()?.iter() {
            creature |= term.cast_exact::<PyString>().ok()?.to_str().ok()? == "creature";
        }
        let observed_zone = row.getattr(zone).ok()?;
        let phased_out = row.getattr(phased).ok()?;
        if selected_controller.is_some_and(|selected| controller != Some(selected))
            || observed_zone.cast_exact::<PyString>().ok()?.to_str().ok()? != selected_zone
            || phased_out.cast_exact::<PyBool>().ok()?.is_true()
            || !creature
        {
            continue;
        }
        visit(index, &row)?;
    }
    Some(())
}
