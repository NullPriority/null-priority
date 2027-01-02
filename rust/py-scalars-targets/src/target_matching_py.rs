use _np_rules_native::target_matching::{
    OfferGroupBound, accumulate_offer_bounds, distinct_target_assignment,
};
use pyo3::prelude::*;
use pyo3::types::{PyInt, PyList, PySequence, PyString, PyTuple};
use std::collections::{HashMap, HashSet};

#[pyfunction]
pub fn same_controller_target_pair(
    left: Vec<(String, Option<String>)>,
    right: Vec<(String, Option<String>)>,
    distinct: bool,
) -> bool {
    let mut by_controller: HashMap<_, (&str, bool)> = HashMap::new();
    for (reference, controller) in &right {
        let offer = by_controller
            .entry(controller.as_deref())
            .or_insert((reference, false));
        offer.1 |= offer.0 != reference;
    }
    left.iter().any(|(reference, controller)| {
        by_controller
            .get(&controller.as_deref())
            .is_some_and(|&(other, alternative)| !distinct || other != reference || alternative)
    })
}

#[pyfunction]
pub fn target_assignments_feasible(rows: &Bound<'_, PyTuple>) -> Vec<Option<bool>> {
    rows.iter()
        .map(|row| target_assignment_feasible(row.cast_exact::<PyTuple>().ok()?))
        .collect()
}

struct Offer<'py> {
    minimum: usize,
    count: usize,
    candidates: Bound<'py, PySequence>,
}

impl<'py> Offer<'py> {
    fn candidate(&self, index: usize) -> Option<Bound<'py, PyString>> {
        self.candidates
            .get_item(index)
            .ok()?
            .cast_into_exact::<PyString>()
            .ok()
    }
}

fn greedy_assigns(offers: &[Offer<'_>]) -> Option<bool> {
    let mut selected = HashSet::new();
    for offer in offers {
        let mut remaining = offer.minimum;
        for index in 0..offer.count {
            if remaining == 0 {
                break;
            }
            let reference = offer.candidate(index)?;
            let reference = reference.to_str().ok()?;
            if !selected.contains(reference) {
                selected.insert(reference.to_owned());
                remaining -= 1;
            }
        }
        if remaining != 0 {
            return Some(false);
        }
    }
    Some(true)
}

#[pyfunction]
pub fn target_assignment_feasible(groups: &Bound<'_, PyTuple>) -> Option<bool> {
    let mut rows = Vec::with_capacity(groups.len());
    let mut required = 0usize;
    let mut offered = 0usize;
    for group in groups.iter() {
        let pair = group.cast_exact::<PyTuple>().ok()?;
        if pair.len() != 2 {
            return None;
        }
        let minimum = pair
            .get_item(0)
            .ok()?
            .cast_into_exact::<PyInt>()
            .ok()?
            .extract::<usize>()
            .ok()?;
        let candidates = pair.get_item(1).ok()?;
        if !(candidates.is_exact_instance_of::<PyList>()
            || candidates.is_exact_instance_of::<PyTuple>())
        {
            return None;
        }
        let candidates = candidates.cast_into::<PySequence>().ok()?;
        let count = candidates.len().ok()?;
        match accumulate_offer_bounds(minimum, count, &mut required, &mut offered)? {
            OfferGroupBound::Unsatisfiable => return Some(false),
            OfferGroupBound::Skip => continue,
            OfferGroupBound::Ready => {}
        }
        rows.push(Offer {
            minimum,
            count,
            candidates,
        });
    }
    if greedy_assigns(&rows)? {
        return Some(true);
    }
    let materialized = rows
        .iter()
        .map(|offer| {
            Some((
                offer.minimum,
                (0..offer.count)
                    .map(|index| offer.candidate(index))
                    .collect::<Option<Vec<_>>>()?,
            ))
        })
        .collect::<Option<Vec<_>>>()?;
    let borrowed = materialized
        .iter()
        .map(|(minimum, row)| {
            Some((
                *minimum,
                row.iter()
                    .map(|item| item.to_str().ok())
                    .collect::<Option<Vec<_>>>()?,
            ))
        })
        .collect::<Option<Vec<_>>>()?;
    distinct_target_assignment(&borrowed)
}
