//! Prepared is a battlefield designation of an exact object incarnation.

use serde::{Deserialize, Serialize};

/// Preserve the existing snapshot Boolean for the designation.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct PreparedStatus(pub bool);

impl PreparedStatus {
    pub fn is_empty(&self) -> bool {
        !self.0
    }
}
