//! Combine simultaneous trigger outputs in canonical offer order.
use std::collections::HashSet;

use crate::mana_search::Pool;

#[cfg(feature = "python")]
use pyo3::prelude::*;
#[cfg(feature = "python")]
use pyo3::types::PyFrozenSet;

#[cfg(feature = "python")]
#[pyfunction]
pub fn matches_controller_nonland_tap_mana(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Whenever you tap a nonland permanent for mana, ",
        "add one mana of any type that permanent produced."
    ))
}

#[cfg(feature = "python")]
#[pyfunction]
pub fn is_nonland_mana_permanent(types: &Bound<'_, PyFrozenSet>) -> PyResult<bool> {
    Ok(!types.contains("land")?)
}

type Funding = (usize, Pool);
const MAX_COMBINATIONS: usize = 100_000;

#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub fn triggered_mana_choices(rows: Vec<Vec<Funding>>) -> Option<Vec<Vec<usize>>> {
    let mut variants = vec![(Vec::<Funding>::new(), Vec::new())];
    let mut combinations = 0usize;
    for options in rows {
        combinations = combinations.checked_add(variants.len().checked_mul(options.len())?)?;
        if combinations > MAX_COMBINATIONS {
            return None;
        }
        let mut seen = HashSet::new();
        let mut next = Vec::new();
        for (signature, choices) in variants {
            for (option, &(group, pool)) in options.iter().enumerate() {
                let mut combined = signature.clone();
                match combined.binary_search_by_key(&group, |&(key, _)| key) {
                    Ok(position) => {
                        for (amount, add) in combined[position].1.iter_mut().zip(pool) {
                            *amount = amount.checked_add(add)?;
                        }
                    }
                    Err(position) => combined.insert(position, (group, pool)),
                }
                if seen.insert(combined.clone()) {
                    let mut path = choices.clone();
                    path.push(option);
                    next.push((combined, path));
                }
            }
        }
        variants = next;
    }
    Some(variants.into_iter().map(|(_, choices)| choices).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_the_first_equal_funding_route_and_distinguishes_provenance() {
        let white = [1, 0, 0, 0, 0, 0];
        let blue = [0, 1, 0, 0, 0, 0];
        let first = vec![(0, white), (0, blue)];
        let same = triggered_mana_choices(vec![first.clone(), first.clone()]).unwrap();
        assert_eq!(same, vec![vec![0, 0], vec![0, 1], vec![1, 1]]);
        let distinct = triggered_mana_choices(vec![first, vec![(1, white), (1, blue)]]).unwrap();
        assert_eq!(
            distinct,
            vec![vec![0, 0], vec![0, 1], vec![1, 0], vec![1, 1]]
        );
    }
}
