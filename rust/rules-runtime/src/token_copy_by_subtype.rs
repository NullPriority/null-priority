use pyo3::prelude::*;
use pyo3::types::PyModule;
#[pyfunction]
fn native_squirrel_token_copy_text(text: &str) -> bool {
    text.to_lowercase()
        == "create a token that's a copy of target token you control. if that token is a squirrel, instead create two tokens that are copies of it."
}
#[pyfunction]
fn native_squirrel_token_copy_count(subtypes: Vec<String>) -> usize {
    if subtypes.iter().any(|kind| kind == "squirrel") {
        2
    } else {
        1
    }
}
#[pyfunction]
fn native_hazel_mana_line(text: &str) -> bool {
    text.to_lowercase()
        == "{t}, pay 2 life, tap x untapped tokens you control: add x mana in any combination of colors."
}
#[pyfunction]
fn native_hazel_payment(
    selected: Vec<String>,
    output: Vec<(String, i64)>,
    candidates: Vec<(String, String)>,
) -> Option<Vec<(String, String)>> {
    use std::collections::{BTreeMap, BTreeSet};
    let legal: BTreeMap<_, _> = candidates.into_iter().collect();
    let mut seen = BTreeSet::new();
    let mut result = Vec::new();
    for reference in selected {
        if !seen.insert(reference.clone()) {
            return None;
        }
        result.push((reference.clone(), legal.get(&reference)?.clone()));
    }
    let mut colors = BTreeSet::new();
    let mut total: i64 = 0;
    for (color, amount) in output {
        if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G")
            || amount < 0
            || !colors.insert(color)
        {
            return None;
        }
        total = total.checked_add(amount)?;
    }
    if total != result.len() as i64 {
        return None;
    }
    Some(result)
}

#[pyfunction]
fn native_hazel_token_candidates(rows: Vec<(String, bool, bool, bool, bool, bool)>) -> Vec<usize> {
    let mut found: Vec<_> = rows
        .into_iter()
        .enumerate()
        .filter_map(
            |(index, (reference, battlefield, phased, controlled, token, tapped))| {
                if battlefield && !phased && controlled && token && !tapped {
                    Some((reference, index))
                } else {
                    None
                }
            },
        )
        .collect();
    found.sort_by(|a, b| a.0.cmp(&b.0));
    found.into_iter().map(|(_, index)| index).collect()
}

#[pyfunction]
fn native_cast_history_token_copy_text(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").replace('’', "'").eq_ignore_ascii_case(concat!(
        "Create X tokens that are copies of another target creature you control, where X is one plus ",
        "the number of instant and sorcery spells you've cast this turn. They gain haste. ",
        "Exile them at the beginning of the next end step."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_squirrel_token_copy_text, module)?)?;
    module.add_function(wrap_pyfunction!(native_squirrel_token_copy_count, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_cast_history_token_copy_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_hazel_mana_line, module)?)?;
    module.add_function(wrap_pyfunction!(native_hazel_payment, module)?)?;
    module.add_function(wrap_pyfunction!(native_hazel_token_candidates, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn token_candidate_selection_excludes_source_tapped_and_foreign() {
        let r = vec![
            ("z".into(), true, false, true, true, false),
            ("a".into(), true, false, true, true, false),
            ("x".into(), true, false, false, true, false),
            ("y".into(), true, false, true, true, true),
        ];
        assert_eq!(native_hazel_token_candidates(r), vec![1, 0]);
    }
}
