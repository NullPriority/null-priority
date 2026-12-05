//! Immutable subscription membership prepared from verified rule descriptors.

use std::collections::BTreeSet;

pub struct ObserverInterest {
    oracles: BTreeSet<String>,
}

impl ObserverInterest {
    pub fn prepare(oracles: impl IntoIterator<Item = String>) -> Self {
        Self {
            oracles: oracles.into_iter().collect(),
        }
    }

    pub fn contains(&self, oracle: &str) -> bool {
        self.oracles.contains(oracle)
    }
}
