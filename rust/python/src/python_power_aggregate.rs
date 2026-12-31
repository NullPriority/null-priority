use crate::live_battlefield_count_grammar::compare_seat_counts;
use _np_rules_native::object_query::{StaticQuery, matches_numeric};
use crate::object_query_py::{
    InternedQueryFields, InternedRowCoreFields, RowCache, accepts_row, query_supported_direct,
    read_bool_attr, read_opt_str_attr, read_stat_attr, read_tuple_attr, validate_row_type,
};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyFloat, PyInt, PyList, PyString, PyTuple, PyType};
use std::cmp::Ordering;
use std::collections::{HashMap, HashSet};

const STAT_POWER: u8 = 0;
const STAT_TOUGHNESS: u8 = 1;
const STAT_MANA_VALUE: u8 = 2;

const REDUCE_SUM: u8 = 0;
const REDUCE_DISTINCT_COUNT: u8 = 1;
const REDUCE_MAXIMUM: u8 = 2;
const REDUCE_COUNT_AT_LEAST: u8 = 3;

const CMP_LESS_THAN_OWN: u8 = 0;
const CMP_GREATER_THAN_OWN: u8 = 1;

const EXACT_F64_INT_LIMIT: f64 = (1i64 << 53) as f64;
const EXACT_I64_INT_LIMIT: i64 = 1i64 << 53;

struct SimpleFilter<'a> {
    zone: Option<&'a str>,
    type_all: Option<&'a str>,
    controller: Option<&'a str>,
    include_phased_out: bool,
}

#[inline]
fn simple_filter(query: &StaticQuery) -> Option<SimpleFilter<'_>> {
    let (
        zones,
        (types_all, types_any, excluded_types),
        (subtypes_all, subtypes_any, excluded_subtypes),
        (supertypes_all, excluded_supertypes),
        (colors_all, colors_any, colors_none),
        colorless,
        include_phased_out,
    ) = &query.plan;
    if zones.len() > 1
        || types_all.len() > 1
        || !types_any.is_empty()
        || !excluded_types.is_empty()
        || !subtypes_all.is_empty()
        || !subtypes_any.is_empty()
        || !excluded_subtypes.is_empty()
        || !supertypes_all.is_empty()
        || !excluded_supertypes.is_empty()
        || !colors_all.is_empty()
        || !colors_any.is_empty()
        || !colors_none.is_empty()
        || colorless.is_some()
        || query.owner.is_some()
        || query.nonowner_control
        || !query.excluded_controllers.is_empty()
        || query.commander.is_some()
        || query.token.is_some()
        || query.tapped.is_some()
        || query.known_to_actor.is_some()
        || query.exclude_ref.is_some()
        || query.mana_value_max.is_some()
        || query.minimum_color_count.is_some()
        || !query.keywords_all.is_empty()
        || !query.keywords_none.is_empty()
        || query.numeric.is_some()
        || query.state.is_some()
        || query.counters.is_some()
        || !query.receiver_union.is_empty()
    {
        return None;
    }
    Some(SimpleFilter {
        zone: zones.first().map(String::as_str),
        type_all: types_all.first().map(String::as_str),
        controller: query.controller.as_deref(),
        include_phased_out: *include_phased_out,
    })
}

#[inline]
fn for_each_row<'py>(
    rows: &Bound<'py, PyAny>,
    mut visit: impl FnMut(usize, Bound<'py, PyAny>) -> Option<()>,
) -> Option<()> {
    if let Ok(tuple) = rows.cast_exact::<PyTuple>() {
        for (index, row) in tuple.iter().enumerate() {
            visit(index, row)?;
        }
        Some(())
    } else if let Ok(list) = rows.cast_exact::<PyList>() {
        for (index, row) in list.iter().enumerate() {
            visit(index, row)?;
        }
        Some(())
    } else {
        None
    }
}

#[inline]
fn exact_nonneg_mana_value(mv: f64) -> Option<i64> {
    if !mv.is_finite() || mv < 0.0 || mv.fract() != 0.0 || mv >= EXACT_F64_INT_LIMIT {
        return None;
    }
    Some(mv as i64)
}

#[inline]
fn read_exact_mana_value<'py>(
    row: &Bound<'py, PyAny>,
    field: &Bound<'py, PyString>,
) -> Option<i64> {
    let value = row.getattr(field).ok()?;
    if let Ok(int_val) = value.cast_exact::<PyInt>() {
        let raw = int_val.extract::<i64>().ok()?;
        (0..EXACT_I64_INT_LIMIT).contains(&raw).then_some(raw)
    } else if let Ok(float_val) = value.cast_exact::<PyFloat>() {
        exact_nonneg_mana_value(float_val.value())
    } else {
        None
    }
}

#[inline]
fn tuple_contains_exact_str(types: &Bound<'_, PyTuple>, target: &str) -> Option<bool> {
    let mut found = false;
    for term in types.iter() {
        found |= term.cast_exact::<PyString>().ok()?.to_str().ok()? == target;
    }
    Some(found)
}

#[inline]
fn is_creature_tuple(types: &Bound<'_, PyTuple>) -> Option<bool> {
    tuple_contains_exact_str(types, "creature")
}

#[inline]
fn query_requires_creature(query: &StaticQuery) -> bool {
    query.plan.1.0.iter().any(|term| term == "creature")
}

#[inline]
fn matches_simple_filter<'py>(
    row: &Bound<'py, PyAny>,
    fields: &InternedRowCoreFields<'py>,
    filter: &SimpleFilter<'_>,
) -> Option<bool> {
    if !filter.include_phased_out && read_bool_attr(row, fields.phased_out)? {
        return Some(false);
    }
    if let Some(expected_zone) = filter.zone {
        let observed = row.getattr(fields.zone).ok()?;
        if observed.cast_exact::<PyString>().ok()?.to_str().ok()? != expected_zone {
            return Some(false);
        }
    }
    if let Some(expected_ctrl) = filter.controller {
        let ctrl_attr = read_opt_str_attr(row, fields.controller)?;
        let matches = match ctrl_attr.as_ref() {
            Some(s) => s.to_str().ok()? == expected_ctrl,
            None => false,
        };
        if !matches {
            return Some(false);
        }
    }
    if let Some(expected_type) = filter.type_all {
        let observed_types = read_tuple_attr(row, fields.types)?;
        if !tuple_contains_exact_str(&observed_types, expected_type)? {
            return Some(false);
        }
    }
    Some(true)
}

pub(crate) fn public_power_totals_from_rows<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    query: Option<&StaticQuery>,
    frozen_map_type: Option<&Bound<'py, PyType>>,
) -> Option<(i64, usize)> {
    let mut total = 0i64;
    let mut distinct = HashSet::new();
    match query {
        None => {
            visit_creature_powers(rows, row_type, |_, value| {
                total = total.checked_add(value)?;
                distinct.insert(value);
                Some(())
            })?;
        }
        Some(plan) => {
            if !query_supported_direct(plan, frozen_map_type) {
                return None;
            }
            if let Some(filter) = simple_filter(plan) {
                let fields = InternedRowCoreFields::new(rows.py());
                for_each_row(rows, |_, row| {
                    validate_row_type(&row, row_type)?;
                    if !matches_simple_filter(&row, &fields, &filter)? {
                        return Some(());
                    }
                    let value = read_stat_attr(&row, fields.effective_power)??;
                    total = total.checked_add(value)?;
                    distinct.insert(value);
                    Some(())
                })?;
            } else {
                let fields = InternedQueryFields::new(rows.py());
                for_each_row(rows, |_, row| {
                    validate_row_type(&row, row_type)?;
                    let mut cache = RowCache::new(&row, &fields, frozen_map_type);
                    if !accepts_row(&mut cache, plan)? {
                        return Some(());
                    }
                    let value = read_stat_attr(&row, fields.core.effective_power)??;
                    total = total.checked_add(value)?;
                    distinct.insert(value);
                    Some(())
                })?;
            }
        }
    }
    Some((total, distinct.len()))
}

#[pyfunction]
pub fn greatest_power_positions(
    rows: &Bound<'_, PyAny>,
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
    rows: &Bound<'py, PyAny>,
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

pub(crate) fn public_characteristic_reduce_from_rows<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    query: &StaticQuery,
    stat: u8,
    reduction: u8,
    min_value: Option<i64>,
    frozen_map_type: Option<&Bound<'py, PyType>>,
) -> Option<i64> {
    if !matches!(stat, STAT_POWER | STAT_TOUGHNESS | STAT_MANA_VALUE) {
        return None;
    }
    match reduction {
        REDUCE_COUNT_AT_LEAST if min_value.is_none() => return None,
        REDUCE_SUM | REDUCE_DISTINCT_COUNT | REDUCE_MAXIMUM if min_value.is_some() => return None,
        REDUCE_SUM | REDUCE_DISTINCT_COUNT | REDUCE_MAXIMUM | REDUCE_COUNT_AT_LEAST => {}
        _ => return None,
    }
    if !query_supported_direct(query, frozen_map_type) {
        return None;
    }
    let py = rows.py();
    let requires_creature = stat != STAT_MANA_VALUE && query_requires_creature(query);
    let mut sum = 0i64;
    let mut count = 0usize;
    let mut max_val: Option<i64> = None;
    let mut distinct: Option<HashSet<i64>> =
        (reduction == REDUCE_DISTINCT_COUNT).then(HashSet::new);
    let threshold = min_value.unwrap_or(0);

    let mut accept_value = |value: i64| -> Option<()> {
        match reduction {
            REDUCE_SUM => {
                sum = sum.checked_add(value)?;
            }
            REDUCE_DISTINCT_COUNT => {
                if let Some(set) = distinct.as_mut() {
                    set.insert(value);
                }
            }
            REDUCE_MAXIMUM => {
                if max_val.is_none_or(|current| value > current) {
                    max_val = Some(value);
                }
            }
            REDUCE_COUNT_AT_LEAST => {
                if value >= threshold {
                    count += 1;
                }
            }
            _ => return None,
        }
        Some(())
    };

    if let Some(filter) = simple_filter(query) {
        let fields = InternedRowCoreFields::new(py);
        let mv_field = (stat == STAT_MANA_VALUE).then(|| intern!(py, "mana_value"));
        for_each_row(rows, |_, row| {
            validate_row_type(&row, row_type)?;
            if !matches_simple_filter(&row, &fields, &filter)? {
                return Some(());
            }
            let value = match stat {
                STAT_MANA_VALUE => read_exact_mana_value(&row, mv_field.unwrap())?,
                STAT_POWER => {
                    if !requires_creature
                        && !is_creature_tuple(&read_tuple_attr(&row, fields.types)?)?
                    {
                        0
                    } else {
                        read_stat_attr(&row, fields.effective_power)??
                    }
                }
                STAT_TOUGHNESS => {
                    if !requires_creature
                        && !is_creature_tuple(&read_tuple_attr(&row, fields.types)?)?
                    {
                        0
                    } else {
                        read_stat_attr(&row, fields.effective_toughness)??
                    }
                }
                _ => return None,
            };
            accept_value(value)
        })?;
    } else {
        let fields = InternedQueryFields::new(py);
        for_each_row(rows, |_, row| {
            validate_row_type(&row, row_type)?;
            let mut cache = RowCache::new(&row, &fields, frozen_map_type);
            if !accepts_row(&mut cache, query)? {
                return Some(());
            }
            let value = match stat {
                STAT_MANA_VALUE => exact_nonneg_mana_value(cache.mana_value_raw()?)?,
                STAT_POWER => {
                    if !requires_creature && !is_creature_tuple(&cache.types()?)? {
                        0
                    } else {
                        read_stat_attr(&row, fields.core.effective_power)??
                    }
                }
                STAT_TOUGHNESS => {
                    if !requires_creature && !is_creature_tuple(&cache.types()?)? {
                        0
                    } else {
                        read_stat_attr(&row, fields.core.effective_toughness)??
                    }
                }
                _ => return None,
            };
            accept_value(value)
        })?;
    }

    match reduction {
        REDUCE_SUM => Some(sum),
        REDUCE_DISTINCT_COUNT => i64::try_from(distinct.as_ref().map_or(0, HashSet::len)).ok(),
        REDUCE_MAXIMUM => Some(max_val.unwrap_or(0)),
        REDUCE_COUNT_AT_LEAST => i64::try_from(count).ok(),
        _ => None,
    }
}

pub(crate) fn greatest_mana_value_positions_from_rows<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    query: &StaticQuery,
    frozen_map_type: Option<&Bound<'py, PyType>>,
) -> Option<Vec<usize>> {
    if !query_supported_direct(query, frozen_map_type) {
        return None;
    }
    let py = rows.py();
    let mut greatest: Option<i64> = None;
    let mut positions = Vec::new();
    let mut record = |index: usize, value: i64| {
        if greatest.is_none_or(|current| value > current) {
            greatest = Some(value);
            positions.clear();
        }
        if greatest == Some(value) {
            positions.push(index);
        }
    };
    if let Some(filter) = simple_filter(query) {
        let fields = InternedRowCoreFields::new(py);
        let mv_field = intern!(py, "mana_value");
        for_each_row(rows, |index, row| {
            validate_row_type(&row, row_type)?;
            if !matches_simple_filter(&row, &fields, &filter)? {
                return Some(());
            }
            record(index, read_exact_mana_value(&row, mv_field)?);
            Some(())
        })?;
    } else {
        let fields = InternedQueryFields::new(py);
        for_each_row(rows, |index, row| {
            validate_row_type(&row, row_type)?;
            let mut cache = RowCache::new(&row, &fields, frozen_map_type);
            if !accepts_row(&mut cache, query)? {
                return Some(());
            }
            record(index, exact_nonneg_mana_value(cache.mana_value_raw()?)?);
            Some(())
        })?;
    }
    Some(positions)
}

#[inline]
fn count_matching_seats<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    query: &StaticQuery,
    frozen_map_type: Option<&Bound<'py, PyType>>,
    mut tally: impl FnMut(&str),
) -> Option<()> {
    let py = rows.py();
    if let Some(filter) = simple_filter(query) {
        let fields = InternedRowCoreFields::new(py);
        for_each_row(rows, |_, row| {
            validate_row_type(&row, row_type)?;
            if filter.include_phased_out && read_bool_attr(&row, fields.phased_out)? {
                return Some(());
            }
            if !matches_simple_filter(&row, &fields, &filter)? {
                return Some(());
            }
            let ctrl_obj = read_opt_str_attr(&row, fields.controller)??;
            tally(ctrl_obj.to_str().ok()?);
            Some(())
        })
    } else {
        let fields = InternedQueryFields::new(py);
        let check_phased = query.plan.6;
        for_each_row(rows, |_, row| {
            validate_row_type(&row, row_type)?;
            let mut cache = RowCache::new(&row, &fields, frozen_map_type);
            if !accepts_row(&mut cache, query)? {
                return Some(());
            }
            if check_phased && read_bool_attr(&row, fields.core.phased_out)? {
                return Some(());
            }
            tally(cache.controller_opt()??);
            Some(())
        })
    }
}

pub fn public_seat_count_compare_from_rows<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    query: &StaticQuery,
    controller: &str,
    active_seats: &Bound<'py, PyTuple>,
    cmp_mode: u8,
    frozen_map_type: Option<&Bound<'py, PyType>>,
) -> Option<usize> {
    let order = match cmp_mode {
        CMP_LESS_THAN_OWN => Ordering::Less,
        CMP_GREATER_THAN_OWN => Ordering::Greater,
        _ => return None,
    };
    if !query_supported_direct(query, frozen_map_type) {
        return None;
    }
    let mut seat_objs = Vec::with_capacity(active_seats.len());
    for item in active_seats.iter() {
        seat_objs.push(item.cast_exact::<PyString>().ok()?.clone());
    }
    if seat_objs.len() <= 8 {
        let mut seat_strs: Vec<&str> = Vec::with_capacity(seat_objs.len());
        let mut slots: Vec<(&str, usize)> = Vec::with_capacity(seat_objs.len() + 1);
        for seat_obj in &seat_objs {
            let s = seat_obj.to_str().ok()?;
            seat_strs.push(s);
            if !slots.iter().any(|(k, _)| *k == s) {
                slots.push((s, 0));
            }
        }
        let own_idx = match slots.iter().position(|(k, _)| *k == controller) {
            Some(idx) => idx,
            None => {
                slots.push((controller, 0));
                slots.len() - 1
            }
        };
        count_matching_seats(rows, row_type, query, frozen_map_type, |ctrl| {
            if let Some((_, count)) = slots.iter_mut().find(|(k, _)| *k == ctrl) {
                *count += 1;
            }
        })?;
        let own = slots[own_idx].1;
        let result = seat_strs
            .iter()
            .filter(|&&seat| {
                seat != controller
                    && slots
                        .iter()
                        .find(|(k, _)| *k == seat)
                        .is_some_and(|(_, c)| c.cmp(&own) == order)
            })
            .count();
        return Some(result);
    }

    let mut counts: HashMap<&str, usize> = HashMap::with_capacity(seat_objs.len() + 1);
    for seat_obj in &seat_objs {
        counts.insert(seat_obj.to_str().ok()?, 0);
    }
    counts.entry(controller).or_insert(0);
    count_matching_seats(rows, row_type, query, frozen_map_type, |ctrl| {
        if let Some(slot) = counts.get_mut(ctrl) {
            *slot += 1;
        }
    })?;
    let mut seats = Vec::with_capacity(seat_objs.len());
    for seat_obj in &seat_objs {
        seats.push(seat_obj.to_str().ok()?);
    }
    Some(compare_seat_counts(
        controller,
        seats.into_iter(),
        &counts,
        order,
    ))
}

pub fn public_seat_counts_from_rows<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    query: &StaticQuery,
    seats: &Bound<'py, PyTuple>,
    frozen_map_type: Option<&Bound<'py, PyType>>,
) -> Option<Vec<usize>> {
    if !query_supported_direct(query, frozen_map_type) {
        return None;
    }
    let mut seat_objs = Vec::with_capacity(seats.len());
    for item in seats.iter() {
        seat_objs.push(item.cast_exact::<PyString>().ok()?.clone());
    }
    if seat_objs.len() <= 8 {
        let mut slots: Vec<(&str, usize)> = Vec::with_capacity(seat_objs.len());
        let mut out_idx: Vec<usize> = Vec::with_capacity(seat_objs.len());
        for seat_obj in &seat_objs {
            let s = seat_obj.to_str().ok()?;
            let idx = match slots.iter().position(|(k, _)| *k == s) {
                Some(i) => i,
                None => {
                    slots.push((s, 0));
                    slots.len() - 1
                }
            };
            out_idx.push(idx);
        }
        count_matching_seats(rows, row_type, query, frozen_map_type, |ctrl| {
            if let Some((_, count)) = slots.iter_mut().find(|(k, _)| *k == ctrl) {
                *count += 1;
            }
        })?;
        return Some(out_idx.into_iter().map(|i| slots[i].1).collect());
    }

    let mut counts: HashMap<&str, usize> = HashMap::with_capacity(seat_objs.len());
    for seat_obj in &seat_objs {
        counts.insert(seat_obj.to_str().ok()?, 0);
    }
    count_matching_seats(rows, row_type, query, frozen_map_type, |ctrl| {
        if let Some(slot) = counts.get_mut(ctrl) {
            *slot += 1;
        }
    })?;
    let mut out = Vec::with_capacity(seat_objs.len());
    for seat_obj in &seat_objs {
        out.push(counts.get(seat_obj.to_str().ok()?).copied().unwrap_or(0));
    }
    Some(out)
}

fn visit_creature_powers<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    mut visit: impl FnMut(usize, i64) -> Option<()>,
) -> Option<()> {
    let fields = InternedRowCoreFields::new(rows.py());
    for_each_row(rows, |index, row| {
        validate_row_type(&row, row_type)?;
        if read_bool_attr(&row, fields.phased_out)? {
            return Some(());
        }
        let observed_zone = row.getattr(fields.zone).ok()?;
        if observed_zone.cast_exact::<PyString>().ok()?.to_str().ok()? != "battlefield" {
            return Some(());
        }
        let observed_types = read_tuple_attr(&row, fields.types)?;
        if !is_creature_tuple(&observed_types)? {
            return Some(());
        }
        let value = read_stat_attr(&row, fields.effective_power)??;
        visit(index, value)
    })
}

fn visit_creatures<'py>(
    rows: &Bound<'py, PyAny>,
    row_type: &Bound<'py, PyType>,
    selected_controller: Option<&str>,
    selected_zone: &str,
    fields: &InternedRowCoreFields<'py>,
    mut visit: impl FnMut(usize, &Bound<'py, PyAny>) -> Option<()>,
) -> Option<()> {
    for_each_row(rows, |index, row| {
        validate_row_type(&row, row_type)?;
        if read_bool_attr(&row, fields.phased_out)? {
            return Some(());
        }
        let observed_zone = row.getattr(fields.zone).ok()?;
        if observed_zone.cast_exact::<PyString>().ok()?.to_str().ok()? != selected_zone {
            return Some(());
        }
        let controller_attr = read_opt_str_attr(&row, fields.controller)?;
        let controller = match controller_attr.as_ref() {
            Some(value) => Some(value.to_str().ok()?),
            None => None,
        };
        if selected_controller.is_some_and(|selected| controller != Some(selected)) {
            return Some(());
        }
        let observed_types = read_tuple_attr(&row, fields.types)?;
        if !is_creature_tuple(&observed_types)? {
            return Some(());
        }
        visit(index, &row)
    })
}
