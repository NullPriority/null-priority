use _np_rules_native::affected_permanents::{
    AffectedSelectionError, ControllerRelation, ManaValueBound, ManaValueCmp,
};
use _np_rules_native::object_query::StaticQuery;
use crate::object_query_py::{
    InternedQueryFields, RowCache, accepts_row, query_supported_direct, read_opt_str_attr,
    read_str_attr, validate_row_type,
};
use pyo3::exceptions::PyValueError;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyString, PyTuple, PyType};
use std::collections::{HashMap, HashSet};

const EXACT_INT_LIMIT_U64: u64 = 1u64 << 53;
const ALL_COLORS_MASK: u8 = 0b1_1111;

fn collect_exact_strs<'py>(tuple: &Bound<'py, PyTuple>) -> Option<Vec<Bound<'py, PyString>>> {
    let mut out = Vec::with_capacity(tuple.len());
    for item in tuple.iter() {
        out.push(item.cast_exact::<PyString>().ok()?.clone());
    }
    Some(out)
}

fn tuple_contains_str(tuple: &Bound<'_, PyTuple>, target: &str) -> Option<bool> {
    let mut found = false;
    for item in tuple.iter() {
        let s = item.cast_exact::<PyString>().ok()?.to_str().ok()?;
        if s == target {
            found = true;
        }
    }
    Some(found)
}

fn tuple_is_missing_a_color(tuple: &Bound<'_, PyTuple>) -> Option<bool> {
    let mut present = 0u8;
    for item in tuple.iter() {
        let s = item.cast_exact::<PyString>().ok()?.to_str().ok()?;
        present |= match s {
            "W" => 1,
            "U" => 2,
            "B" => 4,
            "R" => 8,
            "G" => 16,
            _ => 0,
        };
    }
    Some(present != ALL_COLORS_MASK)
}

struct SurvivorObj<'py> {
    index: usize,
    order_rank: usize,
    logical_id: Bound<'py, PyString>,
    object_id: Bound<'py, PyString>,
    reference: Bound<'py, PyString>,
}

struct SurvivorView<'a> {
    index: usize,
    order_rank: usize,
    logical_id: &'a str,
    object_id: &'a str,
    reference: &'a str,
}

fn map_error(py: Python<'_>, err: AffectedSelectionError) -> PyErr {
    if err.is_mana_value_error() {
        return PyValueError::new_err(err.message());
    }
    static ERROR_TYPE: PyOnceLock<Py<PyType>> = PyOnceLock::new();
    let error_type = match ERROR_TYPE.get_or_try_init(py, || {
        let cls = py
            .import("quorune.affected_permanents")?
            .getattr("AffectedPermanentSetError")?
            .cast_into::<PyType>()?;
        Ok::<_, PyErr>(cls.unbind())
    }) {
        Ok(cls) => cls,
        Err(import_err) => return import_err,
    };
    match error_type.bind(py).call1((err.message(),)) {
        Ok(exc) => PyErr::from_value(exc),
        Err(call_err) => call_err,
    }
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn select_affected_positions_from_rows<'py>(
    py: Python<'py>,
    rows: &Bound<'py, PyTuple>,
    row_type: &Bound<'py, PyType>,
    query: &StaticQuery,
    actor: &str,
    active_seats: &Bound<'py, PyTuple>,
    apnap_order: &Bound<'py, PyTuple>,
    controller_relation: u8,
    target_controller: Option<&str>,
    exclude_source: bool,
    source_ref: Option<&str>,
    mana_value_filter: Option<(u8, u64)>,
    missing_color: bool,
    random_survivor: Option<&str>,
    reached_seats: Option<&Bound<'py, PyTuple>>,
    frozen_map_type: Option<&Bound<'py, PyType>>,
) -> PyResult<Option<Vec<usize>>> {
    if !query_supported_direct(query, frozen_map_type) {
        return Ok(None);
    }
    let controller_relation = match controller_relation {
        0 => ControllerRelation::Any,
        1 => ControllerRelation::Actor,
        2 => ControllerRelation::Opponents,
        3 => ControllerRelation::TargetPlayer,
        _ => return Ok(None),
    };
    let mana_value_filter = match mana_value_filter {
        None => None,
        Some((cmp_code, value)) if value < EXACT_INT_LIMIT_U64 => {
            let cmp = match cmp_code {
                0 => ManaValueCmp::Equal,
                1 => ManaValueCmp::AtMost,
                2 => ManaValueCmp::AtLeast,
                _ => return Ok(None),
            };
            Some(ManaValueBound { cmp, value })
        }
        Some(_) => return Ok(None),
    };

    let Some(active_objs) = collect_exact_strs(active_seats) else {
        return Ok(None);
    };
    let Some(apnap_objs) = collect_exact_strs(apnap_order) else {
        return Ok(None);
    };
    let reached_objs = match reached_seats {
        None => None,
        Some(tuple) => {
            let Some(objs) = collect_exact_strs(tuple) else {
                return Ok(None);
            };
            Some(objs)
        }
    };

    // 1. Plan validation (matches quorune/affected_permanents.py:442-461).
    if actor.is_empty() {
        return Err(map_error(py, AffectedSelectionError::InvalidActor));
    }
    let mut active_set: HashSet<&str> = HashSet::with_capacity(active_objs.len());
    for obj in &active_objs {
        let Ok(seat) = obj.to_str() else {
            return Ok(None);
        };
        if !active_set.insert(seat) {
            return Err(map_error(py, AffectedSelectionError::InvalidApnapView));
        }
    }
    if !active_set.contains(actor) || apnap_objs.len() != active_set.len() {
        return Err(map_error(py, AffectedSelectionError::InvalidApnapView));
    }
    let mut order_index: HashMap<&str, usize> = HashMap::with_capacity(apnap_objs.len());
    for (index, obj) in apnap_objs.iter().enumerate() {
        let Ok(seat) = obj.to_str() else {
            return Ok(None);
        };
        if !active_set.contains(seat) || order_index.insert(seat, index).is_some() {
            return Err(map_error(py, AffectedSelectionError::InvalidApnapView));
        }
    }
    if exclude_source && !source_ref.is_some_and(|s| !s.is_empty()) {
        return Err(map_error(py, AffectedSelectionError::InvalidSource));
    }
    let reached_set: Option<HashSet<&str>> = if let Some(ref objs) = reached_objs {
        let mut set: HashSet<&str> = HashSet::with_capacity(objs.len());
        for obj in objs {
            let Ok(seat) = obj.to_str() else {
                return Ok(None);
            };
            if seat.is_empty() || !set.insert(seat) {
                return Err(map_error(py, AffectedSelectionError::InvalidReachedSeats));
            }
        }
        if !set.contains(actor) {
            return Err(map_error(py, AffectedSelectionError::InvalidReachedSeats));
        }
        Some(set)
    } else {
        None
    };

    let target_active = matches!(
        (controller_relation, target_controller),
        (ControllerRelation::TargetPlayer, Some(target)) if active_set.contains(target)
    );
    let target_inactive =
        controller_relation == ControllerRelation::TargetPlayer && !target_active;

    let fields = InternedQueryFields::new(py);
    let f_object_id = intern!(py, "object_id");
    let f_logical_object_id = intern!(py, "logical_object_id");
    let f_battle_protector = intern!(py, "battle_protector");

    // 2. Pre-query reached_seats controller check on ALL battlefield rows.
    if reached_set.is_some() {
        for row in rows.iter() {
            if validate_row_type(&row, row_type).is_none() {
                return Ok(None);
            }
            let mut cache = RowCache::new(&row, &fields, frozen_map_type);
            let Some(zone) = cache.zone() else {
                return Ok(None);
            };
            if zone == "battlefield" {
                match cache.controller_opt() {
                    None => return Ok(None),
                    Some(None) => {
                        return Err(map_error(
                            py,
                            AffectedSelectionError::UnknownPermanentController,
                        ));
                    }
                    Some(Some(ctrl)) => {
                        if !order_index.contains_key(ctrl) {
                            return Err(map_error(
                                py,
                                AffectedSelectionError::UnknownPermanentController,
                            ));
                        }
                    }
                }
            }
        }
    }

    // 3. Zero-clone attached filter-first pass.
    // TargetControllerInactive is intentionally deferred until after this loop
    // so InvalidManaValueFact (ValueError) preserves Python error ordering.
    let mut survivor_indices: Vec<usize> = Vec::new();
    for (index, row) in rows.iter().enumerate() {
        if reached_set.is_none() && validate_row_type(&row, row_type).is_none() {
            return Ok(None);
        }
        let mut cache = RowCache::new(&row, &fields, frozen_map_type);
        if let Some(ref reached) = reached_set {
            let Some(zone) = cache.zone() else {
                return Ok(None);
            };
            if zone == "battlefield" {
                let Some(Some(ctrl)) = cache.controller_opt() else {
                    return Ok(None);
                };
                let in_controller_reach = reached.contains(ctrl);
                let in_battle_reach = if in_controller_reach {
                    false
                } else {
                    match read_opt_str_attr(&row, f_battle_protector) {
                        None => return Ok(None),
                        Some(None) => false,
                        Some(Some(bp_obj)) => {
                            let Ok(bp) = bp_obj.to_str() else {
                                return Ok(None);
                            };
                            if reached.contains(bp) {
                                let Some(types) = cache.types() else {
                                    return Ok(None);
                                };
                                let Some(is_battle) = tuple_contains_str(&types, "battle")
                                else {
                                    return Ok(None);
                                };
                                is_battle
                            } else {
                                false
                            }
                        }
                    }
                };
                if !in_controller_reach && !in_battle_reach {
                    continue;
                }
            }
        }
        match accepts_row(&mut cache, query) {
            Some(true) => {}
            Some(false) => continue,
            None => return Ok(None),
        }
        if missing_color {
            let Some(colors) = cache.colors() else {
                return Ok(None);
            };
            match tuple_is_missing_a_color(&colors) {
                Some(true) => {}
                Some(false) => continue,
                None => return Ok(None),
            }
        }
        if let Some(mv_bound) = mana_value_filter {
            let Some(mv) = cache.mana_value_raw() else {
                return Ok(None);
            };
            if !mv.is_finite() || mv < 0.0 {
                return Err(map_error(py, AffectedSelectionError::InvalidManaValueFact));
            }
            let bound = mv_bound.value as f64;
            let matched = match mv_bound.cmp {
                ManaValueCmp::Equal => mv == bound,
                ManaValueCmp::AtMost => mv <= bound,
                ManaValueCmp::AtLeast => mv >= bound,
            };
            if !matched {
                continue;
            }
        }
        if target_inactive {
            continue;
        }
        match controller_relation {
            ControllerRelation::Any => {}
            ControllerRelation::Actor => match cache.controller_opt() {
                Some(Some(ctrl)) if ctrl == actor => {}
                Some(_) => continue,
                None => return Ok(None),
            },
            ControllerRelation::Opponents => match cache.controller_opt() {
                Some(Some(ctrl)) if ctrl == actor => continue,
                Some(_) => {}
                None => return Ok(None),
            },
            ControllerRelation::TargetPlayer => {
                let Some(target) = target_controller else {
                    continue;
                };
                match cache.controller_opt() {
                    Some(Some(ctrl)) if ctrl == target => {}
                    Some(_) => continue,
                    None => return Ok(None),
                }
            }
        }
        if exclude_source {
            let src = source_ref.unwrap_or("");
            match cache.reference() {
                Some(r) if r == src => continue,
                Some(_) => {}
                None => return Ok(None),
            }
        }
        survivor_indices.push(index);
    }

    if target_inactive {
        return Err(map_error(
            py,
            AffectedSelectionError::TargetControllerInactive,
        ));
    }

    if survivor_indices.is_empty() {
        if let Some(survivor) = random_survivor
            && survivor != "$empty"
        {
            return Err(map_error(py, AffectedSelectionError::InvalidRandomSurvivor));
        }
        return Ok(Some(Vec::new()));
    }

    // 4. Read identity attributes as borrowed PyString handles ONLY for surviving rows.
    let mut survivor_objs: Vec<SurvivorObj<'py>> = Vec::with_capacity(survivor_indices.len());
    for index in survivor_indices {
        let Ok(row) = rows.get_item(index) else {
            return Ok(None);
        };
        let Some(ctrl_opt) = read_opt_str_attr(&row, fields.core.controller) else {
            return Ok(None);
        };
        let order_rank = match ctrl_opt {
            None => {
                return Err(map_error(py, AffectedSelectionError::InvalidPublicIdentity));
            }
            Some(ctrl_obj) => {
                let Ok(ctrl) = ctrl_obj.to_str() else {
                    return Ok(None);
                };
                match order_index.get(ctrl) {
                    Some(&rank) => rank,
                    None => {
                        return Err(map_error(
                            py,
                            AffectedSelectionError::InvalidPublicIdentity,
                        ));
                    }
                }
            }
        };
        let Some(reference) = read_str_attr(&row, fields.reference) else {
            return Ok(None);
        };
        let Some(object_id) = read_str_attr(&row, f_object_id) else {
            return Ok(None);
        };
        let Some(logical_id) = read_str_attr(&row, f_logical_object_id) else {
            return Ok(None);
        };
        survivor_objs.push(SurvivorObj {
            index,
            order_rank,
            logical_id,
            object_id,
            reference,
        });
    }

    let mut views: Vec<SurvivorView<'_>> = Vec::with_capacity(survivor_objs.len());
    for obj in &survivor_objs {
        let (Ok(logical_id), Ok(object_id), Ok(reference)) = (
            obj.logical_id.to_str(),
            obj.object_id.to_str(),
            obj.reference.to_str(),
        ) else {
            return Ok(None);
        };
        if reference.is_empty() || object_id.is_empty() || logical_id.is_empty() {
            return Err(map_error(py, AffectedSelectionError::InvalidPublicIdentity));
        }
        views.push(SurvivorView {
            index: obj.index,
            order_rank: obj.order_rank,
            logical_id,
            object_id,
            reference,
        });
    }

    // 5. random_survivor validation & exclusion.
    if let Some(survivor) = random_survivor {
        let found = views.iter().any(|v| v.object_id == survivor);
        if !found && (!views.is_empty() || survivor != "$empty") {
            return Err(map_error(py, AffectedSelectionError::InvalidRandomSurvivor));
        }
        views.retain(|v| v.object_id != survivor);
    }

    if views.is_empty() {
        return Ok(Some(Vec::new()));
    }
    if views.len() == 1 {
        return Ok(Some(vec![views[0].index]));
    }

    // 6. logical_object_id deduplication (equal object_id overwrites with LATER row).
    let mut deduplicated: HashMap<&str, (&str, usize)> = HashMap::with_capacity(views.len());
    for (view_idx, view) in views.iter().enumerate() {
        match deduplicated.get_mut(view.logical_id) {
            Some((prev_object_id, prev_view_idx)) => {
                if *prev_object_id != view.object_id {
                    return Err(map_error(
                        py,
                        AffectedSelectionError::DuplicateLogicalObject,
                    ));
                }
                *prev_view_idx = view_idx;
            }
            None => {
                deduplicated.insert(view.logical_id, (view.object_id, view_idx));
            }
        }
    }

    // 7. Canonical APNAP sort (UTF-8 str::cmp matches Unicode scalar-value order).
    let mut ordered: Vec<&SurvivorView<'_>> = deduplicated
        .into_values()
        .map(|(_, vi)| &views[vi])
        .collect();
    ordered.sort_unstable_by(|a, b| {
        a.order_rank
            .cmp(&b.order_rank)
            .then_with(|| a.logical_id.cmp(b.logical_id))
            .then_with(|| a.object_id.cmp(b.object_id))
            .then_with(|| a.reference.cmp(b.reference))
    });
    Ok(Some(ordered.into_iter().map(|v| v.index).collect()))
}
