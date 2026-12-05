use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_graveyard_creature_entry_counter(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest=lower.strip_prefix("whenever one or more creatures you control enter, if one or more of them entered from a graveyard or was cast from a graveyard, put two +1/+1 counters on ")?;
    let source = rest.strip_suffix('.')?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyfunction]
fn native_graveyard_cast_three_others(text: &str) -> bool {
    text.to_lowercase()
        == "once during each of your turns, you may cast a creature spell from your graveyard by exiling three other cards from your graveyard in addition to paying its other costs."
}

#[pyfunction]
fn native_distinct_cost_groups(groups: Vec<(usize, Vec<String>)>) -> bool {
    use std::collections::{HashMap, HashSet};
    fn augment(
        slot: usize,
        slots: &[Vec<String>],
        owners: &mut HashMap<String, usize>,
        seen: &mut HashSet<String>,
    ) -> bool {
        for candidate in &slots[slot] {
            if !seen.insert(candidate.clone()) {
                continue;
            }
            if owners
                .get(candidate)
                .copied()
                .map_or(true, |old| augment(old, slots, owners, seen))
            {
                owners.insert(candidate.clone(), slot);
                return true;
            }
        }
        false
    }
    let mut slots = Vec::new();
    for (count, candidates) in groups {
        if count > candidates.len() {
            return false;
        }
        for _ in 0..count {
            slots.push(candidates.clone());
        }
    }
    slots.sort_by_key(Vec::len);
    let mut owners = HashMap::new();
    for slot in 0..slots.len() {
        if !augment(slot, &slots, &mut owners, &mut HashSet::new()) {
            return false;
        }
    }
    true
}

#[pyfunction]
fn native_available_unreserved_references(
    candidates: Vec<String>,
    excluded: Vec<String>,
) -> Vec<String> {
    use std::collections::HashSet;
    let excluded: HashSet<_> = excluded.into_iter().collect();
    candidates
        .into_iter()
        .filter(|reference| !excluded.contains(reference))
        .collect()
}

#[pyfunction]
fn native_exact_three_references(selected: Vec<String>, candidates: Vec<String>) -> bool {
    use std::collections::HashSet;
    let legal: HashSet<_> = candidates.into_iter().collect();
    let mut unique = HashSet::new();
    selected.len() == 3
        && selected
            .into_iter()
            .all(|reference| legal.contains(&reference) && unique.insert(reference))
}

#[pyfunction]
fn native_collect_cost_references(groups: Vec<Vec<String>>) -> Vec<String> {
    use std::collections::BTreeSet;
    groups
        .into_iter()
        .flatten()
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect()
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_graveyard_creature_entry_counter,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_graveyard_cast_three_others,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_distinct_cost_groups, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_available_unreserved_references,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_exact_three_references, module)?)?;
    module.add_function(wrap_pyfunction!(native_collect_cost_references, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn additional_costs_cannot_reuse_reserved_cards() {
        assert_eq!(
            native_available_unreserved_references(vec!["a".into(), "b".into()], vec!["b".into()]),
            vec!["a"]
        );
        assert!(!native_exact_three_references(
            vec!["a".into(), "a".into(), "b".into()],
            vec!["a".into(), "b".into(), "c".into()]
        ));
        assert!(native_exact_three_references(
            vec!["a".into(), "b".into(), "c".into()],
            vec!["a".into(), "b".into(), "c".into()]
        ));
    }
}
