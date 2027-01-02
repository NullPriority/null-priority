//! Combat and battlefield Game Record v3 continuation admission modules
//! (`null-priority-record-combat`).
//!
//! - **Owns**: 6 Cohort 2 continuation modules (`attack`, `battlefield`,
//!   `combat_damage`, `conditions`, `players`, `yield_policy`) and
//!   [`AdmittedBattlefield`].
//! - **Consumers**: `null-priority-game-api`.
//! - **Permitted dependencies**: `np-rules-native`,
//!   `null-priority-record-codec`, `null-priority-record-cohort1`, `serde`,
//!   `serde_json`.
//! - **Invariants**: No `pyo3` or `null-priority-game-api` dependency; exact
//!   preservation of v3 wire error kinds, messages, and serde contracts.
//! - **Exact focused tests**:
//!   `cargo +1.101.0 test -p null-priority-record-combat --features test-support`

#[cfg(feature = "native-game")]
use std::collections::{BTreeMap, BTreeSet};

#[cfg(feature = "native-game")]
use null_priority_record_cohort1::characteristics;

#[cfg(feature = "native-game")]
pub mod attack {
    pub mod apply;
    pub mod read;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod battlefield {
    pub mod apply;
    pub mod read;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod combat_damage {
    pub mod apply;
    pub mod read;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod conditions {
    pub mod apply;
    pub mod read;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod players {
    pub mod apply;
    pub mod read;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod yield_policy {
    pub mod apply;
    pub mod read;
    #[cfg(test)]
    mod tests;
}

/// Owned projection of `battlefield::read::BattlefieldAdmission`
/// so `FullRecordAdmission` in `null-priority-game-api` remains free of
/// self-referential borrows while still exposing the typed borrowed view via
/// [`AdmittedBattlefield::as_battlefield`].
#[cfg(feature = "native-game")]
pub struct AdmittedBattlefield {
    pub attachment_links: Vec<battlefield::read::ValidatedAttachmentLink>,
    pub control_since: BTreeMap<String, u64>,
    pub commander_zone_pending: BTreeMap<String, String>,
    pub face_down: BTreeSet<String>,
    pub phased_out: BTreeSet<String>,
    pub revealed_to: BTreeMap<String, BTreeSet<String>>,
    pub known_to: BTreeMap<String, BTreeSet<String>>,
    pub active_continuous_effect_count: usize,
}

#[cfg(feature = "native-game")]
impl AdmittedBattlefield {
    pub fn from_borrowed(admitted: battlefield::read::BattlefieldAdmission<'_>) -> Self {
        Self {
            attachment_links: admitted.attachment_links,
            control_since: admitted.control_since,
            commander_zone_pending: admitted.commander_zone_pending,
            face_down: admitted.face_down,
            phased_out: admitted.phased_out,
            revealed_to: admitted.revealed_to,
            known_to: admitted.known_to,
            active_continuous_effect_count: admitted.active_continuous_effect_count,
        }
    }

    pub fn as_battlefield<'a>(
        &self,
        characteristics: &'a characteristics::read::CharacteristicsAdmission,
    ) -> battlefield::read::BattlefieldAdmission<'a> {
        battlefield::read::BattlefieldAdmission {
            characteristics,
            attachment_links: self.attachment_links.clone(),
            control_since: self.control_since.clone(),
            commander_zone_pending: self.commander_zone_pending.clone(),
            face_down: self.face_down.clone(),
            phased_out: self.phased_out.clone(),
            revealed_to: self.revealed_to.clone(),
            known_to: self.known_to.clone(),
            active_continuous_effect_count: self.active_continuous_effect_count,
        }
    }
}
