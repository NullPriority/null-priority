//! Exhaust possible affected-player orders of land-mana replacement effects.

use std::collections::{BTreeSet, HashSet};

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

type Bundle = [i64; 6];

#[pyfunction]
fn is_land_mana_replacement(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "If a land is tapped for two or more mana, it produces {C} instead of any other type and amount.",
    )
}

#[pyfunction]
fn land_mana_replacement_outputs(
    base: Bundle,
    doubles: usize,
    triples: usize,
    replacements: usize,
) -> PyResult<Vec<Bundle>> {
    if base.iter().any(|&amount| amount < 0) {
        return Err(PyValueError::new_err(
            "Mana output requires nonnegative quantities",
        ));
    }
    let mut remaining = vec![(base, doubles, triples, replacements)];
    let mut seen = HashSet::new();
    let mut completed = BTreeSet::new();

    while let Some((bundle, doubles, triples, replacements)) = remaining.pop() {
        if !seen.insert((bundle, doubles, triples, replacements)) {
            continue;
        }
        let can_replace =
            replacements > 0 && bundle.iter().map(|&n| i128::from(n)).sum::<i128>() >= 2;
        if can_replace {
            remaining.push(([0, 0, 0, 0, 0, 1], doubles, triples, replacements - 1));
        }
        for (factor, count, next_doubles, next_triples) in [
            (2, doubles, doubles.saturating_sub(1), triples),
            (3, triples, doubles, triples.saturating_sub(1)),
        ] {
            if count == 0 {
                continue;
            }
            let mut output = [0; 6];
            for (result, amount) in output.iter_mut().zip(bundle) {
                *result = amount
                    .checked_mul(factor)
                    .ok_or_else(|| PyValueError::new_err("Mana replacement output is too large"))?;
            }
            remaining.push((output, next_doubles, next_triples, replacements));
        }
        if !can_replace && doubles == 0 && triples == 0 {
            completed.insert(bundle);
        }
    }
    Ok(completed.into_iter().collect())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(is_land_mana_replacement, module)?)?;
    module.add_function(wrap_pyfunction!(land_mana_replacement_outputs, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::land_mana_replacement_outputs;

    #[test]
    fn amount_replacement_can_precede_or_follow_an_applicable_multiplier() {
        assert_eq!(
            land_mana_replacement_outputs([0, 0, 0, 0, 2, 0], 1, 0, 1).unwrap(),
            vec![[0, 0, 0, 0, 0, 1], [0, 0, 0, 0, 0, 2]]
        );
        assert_eq!(
            land_mana_replacement_outputs([0, 0, 0, 0, 1, 0], 1, 0, 1).unwrap(),
            vec![[0, 0, 0, 0, 0, 1]]
        );
        assert_eq!(
            land_mana_replacement_outputs([0, 0, 0, 0, 1, 0], 0, 0, 1).unwrap(),
            vec![[0, 0, 0, 0, 1, 0]]
        );
    }
}
