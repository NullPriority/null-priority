//! Ordered batches of immutable continuous-effect dependencies.

use std::collections::{BTreeMap, HashMap};

pub type EffectRow = (u8, u8, bool, u64, String, Vec<String>);
type Order = (Vec<usize>, Vec<Vec<usize>>);

#[cfg(feature = "python")]
#[pyo3::pyfunction]
pub fn order_layer_effects(rows: Vec<EffectRow>, legacy: bool) -> Option<Order> {
    order(&rows, legacy)
}

fn reaches(start: usize, dependencies: &[Vec<usize>], remaining: &[bool]) -> Vec<bool> {
    let mut seen = vec![false; remaining.len()];
    let mut stack = vec![start];
    seen[start] = true;
    while let Some(node) = stack.pop() {
        for &next in &dependencies[node] {
            if remaining[next] && !seen[next] {
                seen[next] = true;
                stack.push(next);
            }
        }
    }
    seen
}

pub fn order(rows: &[EffectRow], legacy: bool) -> Option<Order> {
    let rows = rows.iter().collect::<Vec<_>>();
    plan(&rows, legacy)
}

pub(crate) fn orders(rows: &[&EffectRow]) -> Option<(Order, Order)> {
    Some((plan(rows, false)?, plan(rows, true)?))
}

fn plan(rows: &[&EffectRow], legacy: bool) -> Option<Order> {
    let mut groups = BTreeMap::<_, Vec<usize>>::new();
    let mut ids = HashMap::new();
    for (index, row) in rows.iter().enumerate() {
        if ids.insert(row.4.as_str(), index).is_some() {
            return None;
        }
        groups.entry((row.0, row.1)).or_default().push(index);
    }
    let mut result = Vec::with_capacity(rows.len());
    let mut cycles = Vec::new();
    for ((layer, sublayer), mut group) in groups {
        group.sort_unstable_by_key(|&i| (!rows[i].2, rows[i].3, rows[i].4.as_str()));
        let local_index: HashMap<_, _> = group
            .iter()
            .enumerate()
            .map(|(local, &global)| (global, local))
            .collect();
        let mut dependencies = group
            .iter()
            .map(|&i| {
                rows[i]
                    .5
                    .iter()
                    .filter_map(|id| ids.get(id.as_str()))
                    .filter_map(|index| {
                        let row = &rows[*index];
                        (row.0 == layer && row.1 == sublayer && (legacy || row.2 == rows[i].2))
                            .then(|| local_index[index])
                    })
                    .collect::<Vec<_>>()
            })
            .collect::<Vec<_>>();
        let mut remaining = vec![true; group.len()];
        let mut incomplete = group.len();
        while incomplete > 0 {
            let ready = (0..group.len())
                .filter(|&i| remaining[i] && dependencies[i].iter().all(|&j| !remaining[j]))
                .collect::<Vec<_>>();
            if !ready.is_empty() {
                for i in ready {
                    result.push(group[i]);
                    remaining[i] = false;
                    incomplete -= 1;
                    // Reconsider released dependents before the next independent row.
                    if !legacy {
                        break;
                    }
                }
                continue;
            }
            if legacy {
                // Historical records apply every remaining row in timestamp
                // order at the first stall.
                let rest = (0..group.len())
                    .filter(|&i| remaining[i])
                    .map(|i| group[i])
                    .collect::<Vec<_>>();
                result.extend_from_slice(&rest);
                cycles.push(rest);
                break;
            }
            // At a stall, find the first strongly connected component with
            // no outside prerequisites, using the same ordering as ready rows.
            let paths = (0..group.len())
                .map(|i| reaches(i, &dependencies, &remaining))
                .collect::<Vec<_>>();
            let component = (0..group.len()).filter(|&i| remaining[i]).find_map(|i| {
                let members = (0..group.len())
                    .filter(|&j| remaining[j] && paths[i][j] && paths[j][i])
                    .collect::<Vec<_>>();
                members
                    .iter()
                    .all(|&j| {
                        dependencies[j]
                            .iter()
                            .all(|&k| !remaining[k] || members.contains(&k))
                    })
                    .then_some(members)
            })?;
            cycles.push(component.iter().map(|&i| group[i]).collect());
            for index in &component {
                dependencies[*index].retain(|item| !component.contains(item));
            }
        }
    }
    Some((result, cycles))
}
