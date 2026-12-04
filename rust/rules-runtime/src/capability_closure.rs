//! Reachability over an already-validated immutable capability registry.

use std::collections::{BTreeSet, HashMap, HashSet};

pub type CapabilityRow = (String, String, Vec<String>, Vec<String>, Vec<String>);

struct Node {
    status: String,
    profiles: Vec<String>,
    blockers: Vec<String>,
    dependencies: Vec<String>,
}

#[cfg_attr(feature = "python", pyo3::pyclass(frozen))]
pub struct CapabilityGraph {
    nodes: HashMap<String, Node>,
}

impl CapabilityGraph {
    pub fn prepare(rows: Vec<CapabilityRow>) -> Self {
        let nodes = rows
            .into_iter()
            .map(|(id, status, profiles, blockers, dependencies)| {
                (
                    id,
                    Node {
                        status,
                        profiles,
                        blockers,
                        dependencies,
                    },
                )
            })
            .collect();
        Self { nodes }
    }

    pub fn closure_members(
        &self,
        requested: &[String],
        profile: &str,
    ) -> (Vec<String>, Vec<String>) {
        let mut reachable = BTreeSet::new();
        let mut blockers = BTreeSet::new();
        let mut seen = HashSet::new();
        let mut pending: Vec<_> = requested.iter().map(String::as_str).collect();
        while let Some(id) = pending.pop() {
            if !seen.insert(id) {
                continue;
            }
            let Some(node) = self.nodes.get(id) else {
                blockers.insert(format!("missing:{id}"));
                continue;
            };
            reachable.insert(id);
            if !node.profiles.iter().any(|allowed| allowed == profile) {
                blockers.insert(format!("profile:{id}:{profile}"));
            }
            if node.status != "trusted" {
                blockers.insert(format!("status:{id}:{}", node.status));
            }
            blockers.extend(
                node.blockers
                    .iter()
                    .map(|reason| format!("blocker:{id}:{reason}")),
            );
            pending.extend(node.dependencies.iter().map(String::as_str));
        }
        (
            reachable.into_iter().map(str::to_owned).collect(),
            blockers.into_iter().collect(),
        )
    }
}

#[cfg(feature = "python")]
#[pyo3::pymethods]
impl CapabilityGraph {
    #[new]
    fn new(rows: Vec<CapabilityRow>) -> Self {
        Self::prepare(rows)
    }

    fn resolve(&self, requested: Vec<String>, profile: &str) -> (Vec<String>, Vec<String>) {
        self.closure_members(&requested, profile)
    }
}
