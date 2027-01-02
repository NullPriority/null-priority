//! Current public facts for fixed-output and single-color mana under CR 605.3b.
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::BTreeMap;

fn valid_operand(name: &str) -> bool {
    !name.is_empty()
        && name.split(' ').all(|word| {
            !word.is_empty() && word != "and" && word.bytes().all(|b| b.is_ascii_lowercase())
        })
}

#[pyfunction]
fn native_board_mana_clause(text: &str) -> Option<(&'static str, Vec<String>)> {
    let text = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase()
        .replace('’', "'");
    match text.as_str() {
        "add {c}. if you have the initiative, add {c}{c} instead." => Some(("initiative", vec![])),
        "add {g}{g}. if you've completed a dungeon, add six {g} instead." => {
            Some(("completed_dungeon", vec![]))
        }
        "add x mana of any one color, where x is the greatest number of creatures you control that have a creature type in common." => {
            Some(("shared_creature_maximum", vec![]))
        }
        _ => {
            let (first, second) = text
                .strip_prefix("add {c}. if you control creatures named ")?
                .strip_suffix(", add {c}{c}{c} instead.")?
                .split_once(" and ")?;
            (first != second && valid_operand(first) && valid_operand(second))
                .then(|| ("named_creatures", vec![first.to_owned(), second.to_owned()]))
        }
    }
}

#[pyfunction]
fn native_board_mana_colors(fact: &str, names: Vec<String>) -> PyResult<&'static str> {
    match fact {
        "initiative" if names.is_empty() => Ok("C"),
        "completed_dungeon" if names.is_empty() => Ok("G"),
        "shared_creature_maximum" if names.is_empty() => Ok("BGRUW"),
        "named_creatures"
            if names.len() == 2
                && names[0] != names[1]
                && names.iter().all(|name| valid_operand(name)) =>
        {
            Ok("C")
        }
        _ => Err(PyValueError::new_err(
            "Unsupported public mana fact or operands",
        )),
    }
}

#[pyfunction]
fn native_shared_maximum_life_clause(text: &str) -> Option<&'static str> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    match normalized.strip_suffix(" x life, where x is the greatest number of creatures you control that have a creature type in common.")? {
        "you gain" => Some("You gain 2 life."),
        "each opponent loses" => Some("Each opponent loses 2 life."),
        _ => None,
    }
}

#[pyfunction]
fn native_shared_creature_maximum(members: Vec<Vec<String>>) -> usize {
    let mut counts = BTreeMap::new();
    for mut row in members {
        if !row.windows(2).all(|pair| pair[0] < pair[1]) {
            row.sort_unstable();
            row.dedup();
        }
        for subtype in row {
            *counts.entry(subtype).or_insert(0usize) += 1;
        }
    }
    counts.values().copied().max().unwrap_or(0)
}

#[pyfunction]
fn native_board_mana_amount(
    fact: &str,
    names: Vec<String>,
    initiative: bool,
    completed: bool,
    members: Vec<Vec<String>>,
) -> PyResult<usize> {
    native_board_mana_colors(fact, names.clone())?;
    Ok(match fact {
        "initiative" => {
            if initiative {
                2
            } else {
                1
            }
        }
        "completed_dungeon" => {
            if completed {
                6
            } else {
                2
            }
        }
        "named_creatures" => {
            let has = |row: &[String], operand: &str| {
                row.iter().any(|value| value.eq_ignore_ascii_case(operand))
            };
            let mut first = false;
            let mut second = false;
            let mut pair = false;
            for row in members {
                let a = has(&row, &names[0]);
                let b = has(&row, &names[1]);
                pair |= (first && b) || (second && a);
                first |= a;
                second |= b;
            }
            if pair { 3 } else { 1 }
        }
        "shared_creature_maximum" => native_shared_creature_maximum(members),
        _ => unreachable!(),
    })
}

// Schema, printed output, exact conditional clause and positive life amount.
const LIFE_RESULTS: &[(u8, &str, &str, u8)] = &[
    (
        13,
        "Add one mana of any color.",
        "If you control a God, a Demigod, or a legendary enchantment, you gain 1 life.",
        1,
    ),
    (
        14,
        "Add {G}.",
        "If you control another Mutant, you gain 1 life.",
        1,
    ),
    (
        15,
        "Add {G} or {U}.",
        "If you control a Nissa planeswalker, you gain 2 life.",
        2,
    ),
];

#[pyfunction]
fn conditional_mana_life_clause(output: &str, tail: &str) -> Option<(u8, u8)> {
    LIFE_RESULTS
        .iter()
        .find(|(_, printed, condition, _)| {
            output
                .trim()
                .eq_ignore_ascii_case(printed.trim_end_matches('.'))
                && tail.trim().eq_ignore_ascii_case(condition)
        })
        .map(|(version, _, _, amount)| (*version, *amount))
}

#[pyfunction]
fn conditional_mana_life_output(version: u8, amount: u8) -> Option<&'static str> {
    LIFE_RESULTS
        .iter()
        .find(|(v, _, _, n)| *v == version && *n == amount)
        .map(|(_, output, _, _)| *output)
}

#[pyfunction]
fn conditional_mana_life_member(
    version: u8,
    same_source: bool,
    types: Vec<String>,
    subtypes: Vec<String>,
    supertypes: Vec<String>,
) -> bool {
    match version {
        13 => {
            subtypes
                .iter()
                .any(|s| matches!(s.as_str(), "god" | "demigod"))
                || (types.iter().any(|s| s == "enchantment")
                    && supertypes.iter().any(|s| s == "legendary"))
        }
        14 => !same_source && subtypes.iter().any(|s| s == "mutant"),
        15 => types.iter().any(|s| s == "planeswalker") && subtypes.iter().any(|s| s == "nissa"),
        _ => false,
    }
}

pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(conditional_mana_life_clause, module)?)?;
    module.add_function(wrap_pyfunction!(conditional_mana_life_output, module)?)?;
    module.add_function(wrap_pyfunction!(conditional_mana_life_member, module)?)?;
    module.add_function(wrap_pyfunction!(native_board_mana_clause, module)?)?;
    module.add_function(wrap_pyfunction!(native_board_mana_colors, module)?)?;
    module.add_function(wrap_pyfunction!(native_board_mana_amount, module)?)?;
    module.add_function(wrap_pyfunction!(native_shared_creature_maximum, module)?)?;
    module.add_function(wrap_pyfunction!(native_shared_maximum_life_clause, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::native_shared_creature_maximum;

    #[test]
    fn shared_creature_maximum_handles_empty_unsorted_and_duplicate_rows() {
        let rows = |data: &[&[&str]]| {
            data.iter()
                .map(|row| row.iter().map(|s| (*s).to_owned()).collect::<Vec<_>>())
                .collect::<Vec<_>>()
        };
        assert_eq!(native_shared_creature_maximum(rows(&[])), 0);
        assert_eq!(native_shared_creature_maximum(rows(&[&[]])), 0);
        assert_eq!(native_shared_creature_maximum(rows(&[&["elf"]])), 1);
        assert_eq!(
            native_shared_creature_maximum(rows(&[
                &["giant", "wizard"],
                &["giant", "warrior"],
                &["elf", "warrior"],
                &["kor", "warrior", "warrior"],
                &["elf", "cleric"],
            ])),
            3
        );
        // Already sorted canonical rows (fast path).
        assert_eq!(
            native_shared_creature_maximum(rows(&[
                &["elf", "goblin", "warrior"],
                &["elf"],
                &["goblin"],
            ])),
            2
        );
        // Duplicate-only row must count as 1, not 3.
        assert_eq!(
            native_shared_creature_maximum(rows(&[&["rat", "rat", "rat"]])),
            1
        );
    }
}
