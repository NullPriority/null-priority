//! Check whether the required slots have distinct legal references.
use std::collections::HashMap;

const MAX_SLOTS: usize = 512;
const MAX_OFFERS: usize = 32_768;

fn claim(
    slot: usize,
    options: &[&[usize]],
    owner: &mut [Option<usize>],
    seen: &mut [usize],
    search: usize,
) -> bool {
    for &reference in options[slot] {
        if owner[reference].is_none() {
            owner[reference] = Some(slot);
            return true;
        }
    }
    for &reference in options[slot] {
        if seen[reference] == search {
            continue;
        }
        seen[reference] = search;
        let previous = owner[reference].expect("unassigned references were handled first");
        if claim(previous, options, owner, seen, search) {
            owner[reference] = Some(slot);
            return true;
        }
    }
    false
}

enum OfferGroupBound {
    Ready,
    Skip,
    Unsatisfiable,
}

fn accumulate_offer_bounds(
    minimum: usize,
    count: usize,
    required: &mut usize,
    offered: &mut usize,
) -> Option<OfferGroupBound> {
    if count < minimum {
        return Some(OfferGroupBound::Unsatisfiable);
    }
    if minimum == 0 {
        return Some(OfferGroupBound::Skip);
    }
    *required = required.checked_add(minimum)?;
    *offered = offered.checked_add(count)?;
    if *required > MAX_SLOTS || *offered > MAX_OFFERS {
        return None;
    }
    Some(OfferGroupBound::Ready)
}

pub fn distinct_target_assignment(groups: &[(usize, Vec<&str>)]) -> Option<bool> {
    let mut references = HashMap::new();
    let mut domains = Vec::new();
    let mut required = 0usize;
    let mut offers = 0usize;
    for (minimum, candidates) in groups {
        match accumulate_offer_bounds(*minimum, candidates.len(), &mut required, &mut offers)? {
            OfferGroupBound::Unsatisfiable => return Some(false),
            OfferGroupBound::Skip => continue,
            OfferGroupBound::Ready => {}
        }
        let mut domain = Vec::with_capacity(candidates.len());
        for &reference in candidates {
            let index = references.len();
            domain.push(*references.entry(reference).or_insert(index));
        }
        domain.sort_unstable();
        domain.dedup();
        if domain.len() < *minimum {
            return Some(false);
        }
        domains.push((*minimum, domain));
    }
    if references.len() < required {
        return Some(false);
    }
    domains.sort_unstable_by_key(|(_, domain)| domain.len());
    let options: Vec<_> = domains
        .iter()
        .flat_map(|(count, domain)| std::iter::repeat_n(domain.as_slice(), *count))
        .collect();
    let mut owners = vec![None; references.len()];
    let mut seen = vec![0; references.len()];
    Some((0..options.len()).all(|slot| claim(slot, &options, &mut owners, &mut seen, slot + 1)))
}

#[cfg(feature = "python")]
pub(crate) mod python {
    use super::{OfferGroupBound, accumulate_offer_bounds, distinct_target_assignment};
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
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_an_augmenting_path_and_detects_overlapping_shortages() {
        let overlapping = vec![
            (1, vec!["B", "A"]),
            (1, vec!["B", "C"]),
            (1, vec!["B", "C"]),
        ];
        assert_eq!(distinct_target_assignment(&overlapping), Some(true));
        let shortage = vec![
            (2, vec!["A", "B"]),
            (1, vec!["A", "B"]),
            (1, vec!["X", "Y", "Z"]),
        ];
        assert_eq!(distinct_target_assignment(&shortage), Some(false));
        assert_eq!(
            distinct_target_assignment(&[(2, vec!["A", "A"])]),
            Some(false)
        );
    }
}
