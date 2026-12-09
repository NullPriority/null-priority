//! Read-only layer two evaluation over committed custody and effect identities.

use std::collections::{BTreeMap, BTreeSet, HashMap};

use crate::layer_order::{self, EffectRow};

type Identity = (String, String);
type Custody = (String, String);
type ControlRow = (
    EffectRow,
    String,
    bool,
    Option<String>,
    Vec<Identity>,
    Option<Identity>,
);

#[cfg_attr(feature = "python", pyo3::pyfunction)]
pub fn evaluate_controller_map(
    cards: BTreeMap<String, Custody>,
    effects: Vec<ControlRow>,
    legacy: bool,
) -> Option<BTreeMap<String, String>> {
    let mut current: HashMap<_, _> = cards
        .iter()
        .map(|(id, (_, controller))| (id.as_str(), controller.as_str()))
        .collect();
    let mut affected = BTreeSet::new();
    let mut remaining = Vec::new();
    let matches = |(id, logical): &Identity| {
        cards
            .get(id)
            .is_some_and(|(incarnation, _)| incarnation == logical)
    };
    for (index, (row, _, _, controller, locked, _)) in effects.iter().enumerate() {
        if row.4.starts_with("control-origin:") {
            let controller = controller.as_deref()?;
            for (id, _) in locked.iter().filter(|identity| matches(identity)) {
                current.insert(id, controller);
                affected.insert(id);
            }
        } else {
            remaining.push(index);
        }
    }

    while !remaining.is_empty() {
        let has_static = remaining.iter().any(|index| effects[*index].2);
        let rows = control_dependencies(&effects, &remaining, &cards, &current);
        let (ordered, _) = layer_order::order(&rows, legacy)?;
        let first_index = remaining[ordered[0]];
        let first = &effects[first_index];
        let mut applied = BTreeSet::new();
        for local in ordered {
            let index = remaining[local];
            let (row, source, static_effect, controller, locked, related) = &effects[index];
            let same_batch = if first.2 {
                index == first_index
            } else {
                !static_effect && source == &first.1 && row.3 == first.0.3
            };
            if has_static && !same_batch {
                continue;
            }
            applied.insert(index);
            let (controller, targets) = if *static_effect {
                let Some(&controller) = current.get(source.as_str()) else {
                    continue;
                };
                (controller, related.as_slice())
            } else {
                (controller.as_deref()?, locked.as_slice())
            };
            for (id, _) in targets.iter().filter(|identity| matches(identity)) {
                current.insert(id, controller);
                affected.insert(id);
            }
        }
        remaining.retain(|index| !applied.contains(index));
    }
    Some(
        affected
            .into_iter()
            .map(|id| (id.clone(), current[id.as_str()].to_owned()))
            .collect(),
    )
}

fn control_dependencies(
    effects: &[ControlRow],
    remaining: &[usize],
    cards: &BTreeMap<String, Custody>,
    current: &HashMap<&str, &str>,
) -> Vec<EffectRow> {
    let mut groups: HashMap<_, Vec<&str>> = HashMap::new();
    let mut changes: HashMap<_, Vec<usize>> = HashMap::new();
    for index in remaining.iter().copied() {
        let (row, source, static_effect, _, locked, related) = &effects[index];
        if !static_effect {
            groups
                .entry((source.as_str(), row.3))
                .or_default()
                .push(&row.4);
        }
        for (id, logical) in locked.iter().chain(related.iter()) {
            changes
                .entry((id.as_str(), logical.as_str()))
                .or_default()
                .push(index);
        }
    }
    remaining
        .iter()
        .map(|index| {
            let (row, source, static_effect, _, _, _) = &effects[*index];
            let mut row = row.clone();
            if *static_effect && let Some((logical, _)) = cards.get(source) {
                let recipients = changes.get(&(source.as_str(), logical.as_str()));
                let mut required: BTreeSet<_> = row.5.into_iter().collect();
                for other in recipients
                    .into_iter()
                    .flatten()
                    .filter(|other| *other != index)
                {
                    let (other_row, other_source, other_static, controller, _, _) =
                        &effects[*other];
                    let controller = if *other_static {
                        current.get(other_source.as_str()).copied()
                    } else {
                        controller.as_deref()
                    };
                    if controller.is_some() && controller != current.get(source.as_str()).copied() {
                        if *other_static {
                            required.insert(other_row.4.clone());
                        } else {
                            required.extend(
                                groups[&(other_source.as_str(), other_row.3)]
                                    .iter()
                                    .map(|id| (*id).to_owned()),
                            );
                        }
                    }
                }
                row.5 = required.into_iter().collect();
            }
            row
        })
        .collect()
}
