//! Pure-Rust affected-permanent selection kernel with optional PyO3 bridge.

use crate::color_deficiency_destruction::is_missing_a_color;
use crate::object_query::{ObjectFacts, StaticQuery, accepts};
use std::collections::{HashMap, HashSet};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ControllerRelation {
    Any,
    Actor,
    Opponents,
    TargetPlayer,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ManaValueCmp {
    Equal,
    AtMost,
    AtLeast,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ManaValueBound {
    pub cmp: ManaValueCmp,
    /// Validated non-negative integer < 2^53 (exact in f64).
    pub value: u64,
}

#[derive(Debug, Clone)]
pub struct AffectedSelectionPlan {
    pub query: StaticQuery,
    pub actor: String,
    pub active_seats: Vec<String>,
    /// Canonical APNAP seat order; index == sort rank.
    pub apnap_order: Vec<String>,
    pub controller_relation: ControllerRelation,
    pub target_controller: Option<String>,
    pub exclude_source: bool,
    pub source_ref: Option<String>,
    pub mana_value_filter: Option<ManaValueBound>,
    pub missing_color: bool,
    pub random_survivor: Option<String>,
    pub reached_seats: Option<Vec<String>>,
}

/// Detached, GIL-free projection of one ObjectQueryResult row.
#[derive(Debug, Clone)]
pub struct AffectedRow {
    pub facts: ObjectFacts,
    pub object_id: String,
    pub logical_object_id: String,
    pub battle_protector: Option<String>,
    /// `false` encodes a missing/null controller (`ObjectQueryResult.controller is None`).
    pub has_controller: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AffectedSelectionError {
    InvalidActor,
    InvalidApnapView,
    InvalidSource,
    InvalidReachedSeats,
    UnknownPermanentController,
    TargetControllerInactive,
    InvalidPublicIdentity,
    InvalidRandomSurvivor,
    DuplicateLogicalObject,
    InvalidManaValueFact,
}

impl AffectedSelectionError {
    /// Exact parity with `quorune/affected_permanents.py` and `mana_value_filter.py`.
    pub const fn message(self) -> &'static str {
        match self {
            Self::InvalidActor => "Affected permanent actor must be a nonempty string",
            Self::InvalidApnapView => "Affected permanent selection requires a complete APNAP view",
            Self::InvalidSource => "Affected permanent source must be a nonempty string",
            Self::InvalidReachedSeats => "Invalid effect controller reach",
            Self::UnknownPermanentController => "Unknown permanent controller",
            Self::TargetControllerInactive => {
                "Affected permanent target controller is no longer active"
            }
            Self::InvalidPublicIdentity => {
                "Affected permanent query returned an invalid public identity"
            }
            Self::InvalidRandomSurvivor => "The random survivor must be chosen at resolution",
            Self::DuplicateLogicalObject => "Affected permanent query repeated one logical object",
            Self::InvalidManaValueFact => "Mana-value facts must be finite nonnegative numbers",
        }
    }

    /// Distinguishes `mana_value_filter.matches()` (raw `ValueError`) from
    /// `AffectedPermanentSetError`.
    pub const fn is_mana_value_error(self) -> bool {
        matches!(self, Self::InvalidManaValueFact)
    }
}

pub fn select_affected_rows(
    rows: &[AffectedRow],
    plan: &AffectedSelectionPlan,
) -> Result<Vec<usize>, AffectedSelectionError> {
    // 1. Plan validation (matches quorune/affected_permanents.py:442-461).
    if plan.actor.is_empty() {
        return Err(AffectedSelectionError::InvalidActor);
    }
    let mut active_set: HashSet<&str> = HashSet::with_capacity(plan.active_seats.len());
    for seat in &plan.active_seats {
        if !active_set.insert(seat.as_str()) {
            return Err(AffectedSelectionError::InvalidApnapView);
        }
    }
    if !active_set.contains(plan.actor.as_str()) || plan.apnap_order.len() != active_set.len() {
        return Err(AffectedSelectionError::InvalidApnapView);
    }
    let mut order_index: HashMap<&str, usize> = HashMap::with_capacity(plan.apnap_order.len());
    for (index, seat) in plan.apnap_order.iter().enumerate() {
        if !active_set.contains(seat.as_str()) || order_index.insert(seat.as_str(), index).is_some()
        {
            return Err(AffectedSelectionError::InvalidApnapView);
        }
    }
    if plan.exclude_source && !plan.source_ref.as_deref().is_some_and(|s| !s.is_empty()) {
        return Err(AffectedSelectionError::InvalidSource);
    }
    let reached_set: Option<HashSet<&str>> = if let Some(reached) = &plan.reached_seats {
        let mut set: HashSet<&str> = HashSet::with_capacity(reached.len());
        for seat in reached {
            if seat.is_empty() || !set.insert(seat.as_str()) {
                return Err(AffectedSelectionError::InvalidReachedSeats);
            }
        }
        if !set.contains(plan.actor.as_str()) {
            return Err(AffectedSelectionError::InvalidReachedSeats);
        }
        Some(set)
    } else {
        None
    };

    // 2. Pre-query reached_seats controller check on ALL battlefield rows (incl. phased-out / non-matching).
    if reached_set.is_some() {
        for row in rows {
            if row.facts.row.0 == "battlefield"
                && (!row.has_controller || !order_index.contains_key(row.facts.controller.as_str()))
            {
                return Err(AffectedSelectionError::UnknownPermanentController);
            }
        }
    }

    // 3. Fused predicate + missing_color + mana_value_filter pass.
    // TargetControllerInactive is intentionally checked AFTER mana_value_filter
    // so InvalidManaValueFact (ValueError) preserves Python error ordering.
    let mut selected: Vec<usize> = Vec::with_capacity(rows.len());
    for (index, row) in rows.iter().enumerate() {
        if let Some(ref reached) = reached_set
            && row.facts.row.0 == "battlefield"
        {
            let in_controller_reach =
                row.has_controller && reached.contains(row.facts.controller.as_str());
            let in_battle_reach = row
                .battle_protector
                .as_deref()
                .is_some_and(|protector| reached.contains(protector))
                && row.facts.row.1.iter().any(|t| t == "battle");
            if !in_controller_reach && !in_battle_reach {
                continue;
            }
        }
        if !accepts(&row.facts, &plan.query) {
            continue;
        }
        if plan.missing_color && !is_missing_a_color(row.facts.row.4.iter().map(String::as_str)) {
            continue;
        }
        if let Some(mv_bound) = plan.mana_value_filter {
            let mv = row.facts.mana_value;
            if !mv.is_finite() || mv < 0.0 {
                return Err(AffectedSelectionError::InvalidManaValueFact);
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
        selected.push(index);
    }

    // Controller relation (checks TargetControllerInactive even when selected is empty).
    match plan.controller_relation {
        ControllerRelation::Any => {}
        ControllerRelation::Actor => {
            selected.retain(|&i| {
                let row = &rows[i];
                row.has_controller && row.facts.controller == plan.actor
            });
        }
        ControllerRelation::Opponents => {
            selected.retain(|&i| {
                let row = &rows[i];
                !row.has_controller || row.facts.controller != plan.actor
            });
        }
        ControllerRelation::TargetPlayer => {
            let Some(target) = plan.target_controller.as_deref() else {
                return Err(AffectedSelectionError::TargetControllerInactive);
            };
            if !active_set.contains(target) {
                return Err(AffectedSelectionError::TargetControllerInactive);
            }
            selected.retain(|&i| {
                let row = &rows[i];
                row.has_controller && row.facts.controller == target
            });
        }
    }

    if plan.exclude_source {
        let source_ref = plan.source_ref.as_deref().unwrap_or("");
        selected.retain(|&i| rows[i].facts.reference != source_ref);
    }

    // 4. Public identity validation on surviving rows.
    for &i in &selected {
        let row = &rows[i];
        if !row.has_controller
            || !order_index.contains_key(row.facts.controller.as_str())
            || row.facts.reference.is_empty()
            || row.object_id.is_empty()
            || row.logical_object_id.is_empty()
        {
            return Err(AffectedSelectionError::InvalidPublicIdentity);
        }
    }

    // 5. random_survivor validation & exclusion.
    if let Some(survivor) = plan.random_survivor.as_deref() {
        let found = selected.iter().any(|&i| rows[i].object_id == survivor);
        if !found && (!selected.is_empty() || survivor != "$empty") {
            return Err(AffectedSelectionError::InvalidRandomSurvivor);
        }
        selected.retain(|&i| rows[i].object_id != survivor);
    }

    // 6. logical_object_id deduplication (equal object_id overwrites with LATER row).
    let mut deduplicated: HashMap<&str, (&str, usize)> = HashMap::with_capacity(selected.len());
    for i in selected {
        let row = &rows[i];
        match deduplicated.get_mut(row.logical_object_id.as_str()) {
            Some((prev_object_id, prev_index)) => {
                if *prev_object_id != row.object_id.as_str() {
                    return Err(AffectedSelectionError::DuplicateLogicalObject);
                }
                *prev_index = i;
            }
            None => {
                deduplicated.insert(row.logical_object_id.as_str(), (row.object_id.as_str(), i));
            }
        }
    }

    // 7. Canonical APNAP sort (UTF-8 str::cmp matches Unicode scalar-value order).
    let mut result: Vec<usize> = deduplicated.into_values().map(|(_, index)| index).collect();
    result.sort_unstable_by(|&a, &b| {
        let ra = &rows[a];
        let rb = &rows[b];
        order_index[ra.facts.controller.as_str()]
            .cmp(&order_index[rb.facts.controller.as_str()])
            .then_with(|| ra.logical_object_id.cmp(&rb.logical_object_id))
            .then_with(|| ra.object_id.cmp(&rb.object_id))
            .then_with(|| ra.facts.reference.cmp(&rb.facts.reference))
    });
    Ok(result)
}

#[cfg(feature = "python")]
mod python_bridge {
    use super::{AffectedSelectionError, ControllerRelation, ManaValueBound, ManaValueCmp};
    use crate::object_query::{
        InternedQueryFields, RowCache, StaticQuery, accepts_row, query_supported_direct,
        read_opt_str_attr, read_str_attr, validate_row_type,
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
    pub fn select_affected_positions_from_rows<'py>(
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
                    return Err(map_error(
                        py,
                        AffectedSelectionError::InvalidPublicIdentity,
                    ));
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
                return Err(map_error(
                    py,
                    AffectedSelectionError::InvalidPublicIdentity,
                ));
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
        let mut ordered: Vec<&SurvivorView<'_>> =
            deduplicated.into_values().map(|(_, vi)| &views[vi]).collect();
        ordered.sort_unstable_by(|a, b| {
            a.order_rank
                .cmp(&b.order_rank)
                .then_with(|| a.logical_id.cmp(b.logical_id))
                .then_with(|| a.object_id.cmp(b.object_id))
                .then_with(|| a.reference.cmp(b.reference))
        });
        Ok(Some(ordered.into_iter().map(|v| v.index).collect()))
    }
}

#[cfg(feature = "python")]
pub use python_bridge::select_affected_positions_from_rows;

#[cfg(test)]
mod tests {
    use super::*;

    fn empty_query() -> StaticQuery {
        StaticQuery {
            plan: (
                vec!["battlefield".to_owned()],
                (Vec::new(), Vec::new(), Vec::new()),
                (Vec::new(), Vec::new(), Vec::new()),
                (Vec::new(), Vec::new()),
                (Vec::new(), Vec::new(), Vec::new()),
                None,
                false,
            ),
            owner: None,
            controller: None,
            nonowner_control: false,
            excluded_controllers: Vec::new(),
            commander: None,
            token: None,
            tapped: None,
            known_to_actor: None,
            exclude_ref: None,
            mana_value_max: None,
            minimum_color_count: None,
            keywords_all: Vec::new(),
            keywords_none: Vec::new(),
            numeric: None,
            state: None,
            counters: None,
            receiver_union: Vec::new(),
        }
    }

    fn base_plan() -> AffectedSelectionPlan {
        AffectedSelectionPlan {
            query: empty_query(),
            actor: "p1".to_owned(),
            active_seats: vec!["p1".to_owned(), "p2".to_owned()],
            apnap_order: vec!["p2".to_owned(), "p1".to_owned()],
            controller_relation: ControllerRelation::Any,
            target_controller: None,
            exclude_source: false,
            source_ref: None,
            mana_value_filter: None,
            missing_color: false,
            random_survivor: None,
            reached_seats: None,
        }
    }

    fn make_row(
        id: &str,
        logical: &str,
        reference: &str,
        controller: Option<&str>,
        types: &[&str],
        colors: &[&str],
        mana_value: f64,
    ) -> AffectedRow {
        AffectedRow {
            facts: ObjectFacts {
                row: (
                    "battlefield".to_owned(),
                    types.iter().map(|s| (*s).to_owned()).collect(),
                    Vec::new(),
                    Vec::new(),
                    colors.iter().map(|s| (*s).to_owned()).collect(),
                    false,
                ),
                owner: "p1".to_owned(),
                controller: controller.unwrap_or("").to_owned(),
                reference: reference.to_owned(),
                commander: false,
                token: false,
                tapped: false,
                known_to_actor: true,
                mana_value,
                keyword_types: Vec::new(),
                power: None,
                toughness: None,
                state_flags: None,
                counters: None,
                counter_total: None,
            },
            object_id: id.to_owned(),
            logical_object_id: logical.to_owned(),
            battle_protector: None,
            has_controller: controller.is_some(),
        }
    }

    #[test]
    fn error_messages_and_kinds_match_python() {
        assert_eq!(
            AffectedSelectionError::InvalidActor.message(),
            "Affected permanent actor must be a nonempty string"
        );
        assert_eq!(
            AffectedSelectionError::InvalidApnapView.message(),
            "Affected permanent selection requires a complete APNAP view"
        );
        assert_eq!(
            AffectedSelectionError::InvalidSource.message(),
            "Affected permanent source must be a nonempty string"
        );
        assert_eq!(
            AffectedSelectionError::InvalidReachedSeats.message(),
            "Invalid effect controller reach"
        );
        assert_eq!(
            AffectedSelectionError::UnknownPermanentController.message(),
            "Unknown permanent controller"
        );
        assert_eq!(
            AffectedSelectionError::TargetControllerInactive.message(),
            "Affected permanent target controller is no longer active"
        );
        assert_eq!(
            AffectedSelectionError::InvalidPublicIdentity.message(),
            "Affected permanent query returned an invalid public identity"
        );
        assert_eq!(
            AffectedSelectionError::InvalidRandomSurvivor.message(),
            "The random survivor must be chosen at resolution"
        );
        assert_eq!(
            AffectedSelectionError::DuplicateLogicalObject.message(),
            "Affected permanent query repeated one logical object"
        );
        assert_eq!(
            AffectedSelectionError::InvalidManaValueFact.message(),
            "Mana-value facts must be finite nonnegative numbers"
        );
        assert!(AffectedSelectionError::InvalidManaValueFact.is_mana_value_error());
        assert!(!AffectedSelectionError::InvalidActor.is_mana_value_error());
    }

    #[test]
    fn plan_validation_errors() {
        let mut plan = base_plan();
        plan.actor.clear();
        assert_eq!(
            select_affected_rows(&[], &plan),
            Err(AffectedSelectionError::InvalidActor)
        );

        let mut plan = base_plan();
        plan.active_seats.push("p1".to_owned());
        assert_eq!(
            select_affected_rows(&[], &plan),
            Err(AffectedSelectionError::InvalidApnapView)
        );

        let mut plan = base_plan();
        plan.apnap_order = vec!["p1".to_owned(), "p3".to_owned()];
        assert_eq!(
            select_affected_rows(&[], &plan),
            Err(AffectedSelectionError::InvalidApnapView)
        );

        let mut plan = base_plan();
        plan.exclude_source = true;
        plan.source_ref = Some(String::new());
        assert_eq!(
            select_affected_rows(&[], &plan),
            Err(AffectedSelectionError::InvalidSource)
        );

        let mut plan = base_plan();
        plan.reached_seats = Some(vec!["p2".to_owned()]);
        assert_eq!(
            select_affected_rows(&[], &plan),
            Err(AffectedSelectionError::InvalidReachedSeats)
        );

        let mut plan = base_plan();
        plan.reached_seats = Some(vec!["p1".to_owned(), "p1".to_owned()]);
        assert_eq!(
            select_affected_rows(&[], &plan),
            Err(AffectedSelectionError::InvalidReachedSeats)
        );
    }

    #[test]
    fn reached_seats_unknown_controller_checks_phased_out_and_non_matching() {
        let mut plan = base_plan();
        plan.query.plan.1.0 = vec!["creature".to_owned()];
        plan.reached_seats = Some(vec!["p1".to_owned()]);

        let mut phased_non_match = make_row("o1", "l1", "r1", Some("p99"), &["land"], &[], 0.0);
        phased_non_match.facts.row.5 = true;
        assert_eq!(
            select_affected_rows(&[phased_non_match], &plan),
            Err(AffectedSelectionError::UnknownPermanentController)
        );

        let null_controller = make_row("o2", "l2", "r2", None, &["artifact"], &[], 0.0);
        assert_eq!(
            select_affected_rows(&[null_controller], &plan),
            Err(AffectedSelectionError::UnknownPermanentController)
        );
    }

    #[test]
    fn battle_protector_only_admits_battle_rows() {
        let mut plan = base_plan();
        plan.reached_seats = Some(vec!["p1".to_owned()]);

        let mut battle = make_row("b1", "lb1", "rb1", Some("p2"), &["battle"], &[], 3.0);
        battle.battle_protector = Some("p1".to_owned());

        let mut stale_nonbattle = make_row("c1", "lc1", "rc1", Some("p2"), &["creature"], &[], 2.0);
        stale_nonbattle.battle_protector = Some("p1".to_owned());

        let in_reach = make_row("c2", "lc2", "rc2", Some("p1"), &["creature"], &[], 1.0);

        assert_eq!(
            select_affected_rows(&[battle, stale_nonbattle, in_reach], &plan),
            Ok(vec![0, 2])
        );
    }

    #[test]
    fn invalid_mana_value_precedes_inactive_target_controller() {
        let mut plan = base_plan();
        plan.controller_relation = ControllerRelation::TargetPlayer;
        plan.target_controller = Some("ghost".to_owned());
        plan.mana_value_filter = Some(ManaValueBound {
            cmp: ManaValueCmp::AtMost,
            value: 3,
        });

        let bad_nan = make_row("o1", "l1", "r1", Some("p1"), &["creature"], &[], f64::NAN);
        assert_eq!(
            select_affected_rows(&[bad_nan], &plan),
            Err(AffectedSelectionError::InvalidManaValueFact)
        );

        let bad_neg = make_row("o2", "l2", "r2", Some("p1"), &["creature"], &[], -0.5);
        assert_eq!(
            select_affected_rows(&[bad_neg], &plan),
            Err(AffectedSelectionError::InvalidManaValueFact)
        );

        let bad_inf = make_row(
            "o3",
            "l3",
            "r3",
            Some("p1"),
            &["creature"],
            &[],
            f64::INFINITY,
        );
        assert_eq!(
            select_affected_rows(&[bad_inf], &plan),
            Err(AffectedSelectionError::InvalidManaValueFact)
        );

        // With no invalid mana value, TargetControllerInactive triggers even on empty selection.
        assert_eq!(
            select_affected_rows(&[], &plan),
            Err(AffectedSelectionError::TargetControllerInactive)
        );
    }

    #[test]
    fn missing_color_bitmask_handles_duplicates_and_unknown_tokens() {
        let mut plan = base_plan();
        plan.query.plan.1.0 = vec!["creature".to_owned()];
        plan.missing_color = true;

        let colorless = make_row("o0", "l0", "r0", Some("p1"), &["creature"], &[], 2.0);
        let four_color_dup = make_row(
            "o1",
            "l1",
            "r1",
            Some("p1"),
            &["creature"],
            &["W", "W", "U", "B", "R", "X"],
            4.0,
        );
        let five_color_dup = make_row(
            "o2",
            "l2",
            "r2",
            Some("p1"),
            &["creature"],
            &["W", "W", "U", "B", "R", "G"],
            5.0,
        );
        assert_eq!(
            select_affected_rows(&[colorless, four_color_dup, five_color_dup], &plan),
            Ok(vec![0, 1])
        );
    }

    #[test]
    fn random_survivor_empty_sentinel_and_selection() {
        let mut plan = base_plan();
        plan.random_survivor = Some("$empty".to_owned());
        assert_eq!(select_affected_rows(&[], &plan), Ok(vec![]));

        let r0 = make_row("o1", "l1", "r1", Some("p1"), &["creature"], &[], 1.0);
        assert_eq!(
            select_affected_rows(&[r0.clone()], &plan),
            Err(AffectedSelectionError::InvalidRandomSurvivor)
        );

        let r1 = make_row("o2", "l2", "r2", Some("p2"), &["creature"], &[], 1.0);
        plan.random_survivor = Some("o1".to_owned());
        assert_eq!(select_affected_rows(&[r0.clone(), r1.clone()], &plan), Ok(vec![1]));

        plan.random_survivor = Some("missing".to_owned());
        assert_eq!(
            select_affected_rows(&[r0, r1], &plan),
            Err(AffectedSelectionError::InvalidRandomSurvivor)
        );
    }

    #[test]
    fn dedup_keeps_later_row_on_equal_object_id_and_rejects_mismatch() {
        let plan = base_plan();
        let first = make_row("o1", "l1", "r_first", Some("p1"), &["creature"], &[], 1.0);
        let later = make_row("o1", "l1", "r_later", Some("p1"), &["creature"], &[], 1.0);
        assert_eq!(select_affected_rows(&[first.clone(), later], &plan), Ok(vec![1]));

        let conflict = make_row("o2", "l1", "r_other", Some("p1"), &["creature"], &[], 1.0);
        assert_eq!(
            select_affected_rows(&[first, conflict], &plan),
            Err(AffectedSelectionError::DuplicateLogicalObject)
        );
    }

    #[test]
    fn invalid_public_identity_rejected() {
        let plan = base_plan();
        let no_ctrl = make_row("o1", "l1", "r1", None, &["creature"], &[], 1.0);
        assert_eq!(
            select_affected_rows(&[no_ctrl], &plan),
            Err(AffectedSelectionError::InvalidPublicIdentity)
        );
        let bad_ref = make_row("o1", "l1", "", Some("p1"), &["creature"], &[], 1.0);
        assert_eq!(
            select_affected_rows(&[bad_ref], &plan),
            Err(AffectedSelectionError::InvalidPublicIdentity)
        );
        let bad_id = make_row("", "l1", "r1", Some("p1"), &["creature"], &[], 1.0);
        assert_eq!(
            select_affected_rows(&[bad_id], &plan),
            Err(AffectedSelectionError::InvalidPublicIdentity)
        );
        let bad_logical = make_row("o1", "", "r1", Some("p1"), &["creature"], &[], 1.0);
        assert_eq!(
            select_affected_rows(&[bad_logical], &plan),
            Err(AffectedSelectionError::InvalidPublicIdentity)
        );
    }

    #[test]
    fn unicode_scalar_value_apnap_tie_break() {
        let plan = base_plan(); // apnap_order = ["p2", "p1"]
        // 'Z' (0x5A) < 'a' (0x61) < 'é' (0xE9) < '😀' (0x1F600)
        let r0 = make_row("o_emo", "l_😀", "r0", Some("p2"), &["creature"], &[], 1.0);
        let r1 = make_row("o_acc", "l_é", "r1", Some("p2"), &["creature"], &[], 1.0);
        let r2 = make_row("o_low", "l_a", "r2", Some("p2"), &["creature"], &[], 1.0);
        let r3 = make_row("o_up", "l_Z", "r3", Some("p2"), &["creature"], &[], 1.0);
        let r4 = make_row("o_p1", "l_A", "r4", Some("p1"), &["creature"], &[], 1.0);
        assert_eq!(
            select_affected_rows(&[r0, r1, r2, r3, r4], &plan),
            Ok(vec![3, 2, 1, 0, 4])
        );
    }

    #[test]
    fn controller_relations_and_exclude_source() {
        let r_p1_src = make_row("o1", "l1", "src", Some("p1"), &["creature"], &[], 1.0);
        let r_p1_other = make_row("o2", "l2", "other", Some("p1"), &["creature"], &[], 2.0);
        let r_p2 = make_row("o3", "l3", "opp", Some("p2"), &["creature"], &[], 3.0);

        let mut plan = base_plan();
        plan.controller_relation = ControllerRelation::Actor;
        plan.exclude_source = true;
        plan.source_ref = Some("src".to_owned());
        assert_eq!(
            select_affected_rows(&[r_p1_src.clone(), r_p1_other.clone(), r_p2.clone()], &plan),
            Ok(vec![1])
        );

        plan.controller_relation = ControllerRelation::Opponents;
        plan.exclude_source = false;
        assert_eq!(
            select_affected_rows(&[r_p1_src.clone(), r_p1_other.clone(), r_p2.clone()], &plan),
            Ok(vec![2])
        );

        plan.controller_relation = ControllerRelation::TargetPlayer;
        plan.target_controller = Some("p1".to_owned());
        plan.mana_value_filter = Some(ManaValueBound {
            cmp: ManaValueCmp::Equal,
            value: 2,
        });
        assert_eq!(
            select_affected_rows(&[r_p1_src, r_p1_other, r_p2], &plan),
            Ok(vec![1])
        );
    }
}
