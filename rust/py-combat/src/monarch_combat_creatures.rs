use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_monarch_combat_creatures_trigger(text: &str) -> bool {
    text.to_lowercase().replace('’', "'")
        == "whenever one or more creatures deal combat damage to you while you're the monarch, tap those creatures and put a stun counter on each of them."
}

#[pyfunction]
fn native_monarch_combat_creature_indices(rows: Vec<(bool, bool, bool, bool, bool)>) -> Vec<usize> {
    rows.into_iter()
        .enumerate()
        .filter_map(|(i, (dealt, combat, player, creature, battlefield))| {
            if dealt && combat && player && creature && battlefield {
                Some(i)
            } else {
                None
            }
        })
        .collect()
}

#[pyfunction]
fn native_monarch_combat_groups(
    rows: Vec<(bool, bool, bool, bool, bool, String, String, String, String)>,
    monarch: Option<String>,
    active: Vec<String>,
) -> PyResult<Vec<(String, Vec<usize>)>> {
    use std::collections::{BTreeMap, BTreeSet};
    let active: BTreeSet<_> = active.into_iter().collect();
    let mut groups: BTreeMap<String, BTreeMap<String, usize>> = BTreeMap::new();
    for (
        index,
        (dealt, combat, player, creature, battlefield, target, identity, object, reference),
    ) in rows.into_iter().enumerate()
    {
        if dealt
            && combat
            && player
            && creature
            && battlefield
            && active.contains(&target)
            && monarch.as_ref() == Some(&target)
        {
            if identity.is_empty() || object.is_empty() || reference.is_empty() {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "Monarch damage requires complete source incarnation identities",
                ));
            }
            groups.entry(target).or_default().insert(identity, index);
        }
    }
    Ok(groups
        .into_iter()
        .map(|(target, members)| (target, members.into_values().collect()))
        .collect())
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_monarch_combat_creatures_trigger,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_monarch_combat_creature_indices,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_monarch_combat_groups, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn batches_are_sorted_deduplicated_and_ignore_nonqualifying_damage() {
        let r = vec![
            (
                true,
                true,
                true,
                true,
                true,
                "B".into(),
                "z@1".into(),
                "z".into(),
                "Z".into(),
            ),
            (
                true,
                true,
                true,
                true,
                true,
                "B".into(),
                "a@1".into(),
                "a".into(),
                "A".into(),
            ),
            (
                true,
                true,
                true,
                true,
                true,
                "B".into(),
                "z@1".into(),
                "z".into(),
                "Z".into(),
            ),
            (
                true,
                false,
                true,
                true,
                true,
                "B".into(),
                "bad@1".into(),
                "bad".into(),
                "Bad".into(),
            ),
        ];
        assert_eq!(
            native_monarch_combat_groups(r, Some("B".into()), vec!["A".into(), "B".into()])
                .unwrap(),
            vec![("B".into(), vec![1, 2])]
        );
    }
}
