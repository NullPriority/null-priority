//! Exhaust possible affected-player orders of land-mana replacement effects.

use std::collections::{BTreeMap, BTreeSet, HashSet};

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

#[pyfunction]
#[pyo3(signature = (text, cost="{T}"))]
fn land_mana_potential_scope(text: &str, cost: &str) -> Option<&'static str> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    if cost != "{T}" {
        return (cost == "{T}, Pay 1 life"
            && normalized == "add one mana of any type that a land you control could produce.")
            .then_some("controlled_types_pay_life");
    }
    match normalized.as_str() {
        "add one mana of any color that a land an opponent controls could produce." => {
            Some("opponent_colors")
        }
        "add one mana of any color that a land you control could produce." => {
            Some("controlled_colors")
        }
        "add one mana of any type that a land you control could produce." => {
            Some("controlled_types")
        }
        "add one mana of any color that a basic land you control could produce." => {
            Some("controlled_basic_colors")
        }
        concat!(
            "add one mana of any type that a land you control could produce. ",
            "if this creature has a +1/+1 counter on it, add three mana of that type instead."
        ) => Some("controlled_types_with_plus_one_counter"),
        _ => None,
    }
}

type Potential = (BTreeSet<String>, BTreeSet<String>);
type Mirror = (String, bool, String, i64, usize, usize, usize);

fn replacement_potential(
    colors: BTreeSet<String>,
    amount: i64,
    doubles: usize,
    triples: usize,
    replacements: usize,
) -> PyResult<BTreeSet<String>> {
    if replacements == 0 {
        return Ok(colors);
    }
    const TYPES: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
    let mut possible = BTreeSet::new();
    for (index, color) in TYPES.iter().enumerate() {
        if colors.contains(*color) {
            let mut bundle = [0; 6];
            bundle[index] = amount;
            for output in land_mana_replacement_outputs(bundle, doubles, triples, replacements)? {
                possible.extend(
                    TYPES
                        .iter()
                        .zip(output)
                        .filter_map(|(kind, count)| (count > 0).then(|| (*kind).to_owned())),
                );
            }
        }
    }
    Ok(possible)
}

#[pyfunction]
fn land_mana_potential_by_controller(
    rows: Vec<(String, Vec<String>, Vec<String>)>,
    mirrors: Vec<Mirror>,
    basic_only: bool,
) -> PyResult<BTreeMap<String, Vec<String>>> {
    let mut outputs: BTreeMap<String, Potential> = rows
        .into_iter()
        .map(|(seat, all, basic)| {
            (
                seat,
                (all.into_iter().collect(), basic.into_iter().collect()),
            )
        })
        .collect();
    loop {
        let mut changed = false;
        for (seat, is_basic, scope, amount, doubles, triples, replacements) in &mirrors {
            let current = outputs
                .get(seat)
                .ok_or_else(|| PyValueError::new_err("Land potential lost its controller"))?;
            let produced: BTreeSet<String> = match scope.as_str() {
                "opponent_colors" => outputs
                    .iter()
                    .filter(|(controller, _)| *controller != seat)
                    .flat_map(|(_, (all, _))| all.iter())
                    .filter(|color| color.as_str() != "C")
                    .cloned()
                    .collect(),
                "controlled_colors" => current
                    .0
                    .iter()
                    .filter(|color| color.as_str() != "C")
                    .cloned()
                    .collect(),
                "controlled_basic_colors" => current
                    .1
                    .iter()
                    .filter(|color| color.as_str() != "C")
                    .cloned()
                    .collect(),
                "controlled_types"
                | "controlled_types_pay_life"
                | "controlled_types_with_plus_one_counter" => current.0.clone(),
                _ => return Err(PyValueError::new_err("Unknown land mana potential scope")),
            };
            let produced =
                replacement_potential(produced, *amount, *doubles, *triples, *replacements)?;
            let (all, basic) = outputs.get_mut(seat).expect("controller was checked");
            changed |= !produced.is_subset(all);
            all.extend(produced.iter().cloned());
            if *is_basic {
                changed |= !produced.is_subset(basic);
                basic.extend(produced);
            }
        }
        if !changed {
            break;
        }
    }
    Ok(outputs
        .into_iter()
        .map(|(seat, (all, basic))| {
            (
                seat,
                if basic_only { basic } else { all }.into_iter().collect(),
            )
        })
        .collect())
}

/// Return the complete printed generic price and sacrifice flag for a pair of colors.
#[pyfunction]
fn distinct_color_source_price(cost: &str, effect: &str) -> Option<(u8, bool)> {
    if !effect.eq_ignore_ascii_case("Add two mana of different colors.") {
        return None;
    }
    match cost {
        "{T}" => Some((0, false)),
        "{2}, {T}, Sacrifice this artifact" => Some((2, true)),
        _ => None,
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(distinct_color_source_price, module)?)?;
    module.add_function(wrap_pyfunction!(land_mana_potential_scope, module)?)?;
    module.add_function(wrap_pyfunction!(land_mana_potential_by_controller, module)?)?;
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
