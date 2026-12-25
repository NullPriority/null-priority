use crate::object_query::{
    InternedRowCoreFields, all_exact_str, matches_numeric, read_opt_str_attr, read_stat_attr,
    read_tuple_attr, validate_row_type,
};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyString, PyTuple, PyType};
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
    let fields = InternedRowCoreFields::new(rows.py());
    let mut positions = Vec::new();
    visit_creatures(rows, row_type, controller, zone, &fields, |index, row| {
        if matches_numeric(
            read_stat_attr(row, fields.effective_power)?,
            read_stat_attr(row, fields.effective_toughness)?,
            predicate,
        ) {
            positions.push(index);
        }
        Some(())
    })?;
    Some(positions)
}

fn visit_creature_powers<'py>(
    rows: &Bound<'py, PyTuple>,
    row_type: &Bound<'py, PyType>,
    mut visit: impl FnMut(usize, i64) -> Option<()>,
) -> Option<()> {
    let fields = InternedRowCoreFields::new(rows.py());
    visit_creatures(
        rows,
        row_type,
        None,
        "battlefield",
        &fields,
        |index, row| visit(index, read_stat_attr(row, fields.effective_power)??),
    )
}

fn visit_creatures<'py>(
    rows: &Bound<'py, PyTuple>,
    row_type: &Bound<'py, PyType>,
    selected_controller: Option<&str>,
    selected_zone: &str,
    fields: &InternedRowCoreFields<'py>,
    mut visit: impl FnMut(usize, &Bound<'py, PyAny>) -> Option<()>,
) -> Option<()> {
    let auxiliary = [
        fields.subtypes,
        fields.supertypes,
        fields.colors,
        fields.keywords,
    ];
    for (index, row) in rows.iter().enumerate() {
        validate_row_type(&row, row_type)?;
        let controller_attr = read_opt_str_attr(&row, fields.controller)?;
        let controller = match controller_attr.as_ref() {
            Some(value) => Some(value.to_str().ok()?),
            None => None,
        };
        for name in auxiliary {
            let values = read_tuple_attr(&row, name)?;
            if !all_exact_str(&values) {
                return None;
            }
        }
        let observed_types = read_tuple_attr(&row, fields.types)?;
        let mut creature = false;
        for term in observed_types.iter() {
            creature |= term.cast_exact::<PyString>().ok()?.to_str().ok()? == "creature";
        }
        let observed_zone = row.getattr(fields.zone).ok()?;
        let phased_out = row.getattr(fields.phased_out).ok()?;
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
