//! Cohort 1 Game Record v3 strict admission readers and writers
//! (`null-priority-record-cohort1`).
//!
//! - **Owns**: The 10 Cohort 1 admission modules (`registration`, `identities`,
//!   `mana`, `casting`, `characteristics`, `combat`, `events`, `entry`,
//!   `abilities`, `schedule`) and [`CohortOneAdmission`].
//! - **Consumers**: `null-priority-game-api` and its Cohort 2 continuation
//!   admission modules.
//! - **Permitted dependencies**: `np-rules-native`,
//!   `null-priority-record-codec`, `serde`, `serde_json`.
//! - **Invariants**: No `pyo3` or `null-priority-game-api` dependency; exact
//!   preservation of v3 wire error kinds, messages, and serde contracts.
//! - **Exact focused tests**:
//!   `cargo +1.101.0 test -p null-priority-record-cohort1 --features test-support`

#[cfg(feature = "native-game")]
pub mod registration {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod identities {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod mana {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod casting {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod characteristics {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod combat {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod events {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod entry {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod abilities {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod schedule {
    pub mod read;
    pub mod write;
    #[cfg(test)]
    mod tests;
}

/// Owned aggregate of the 10 Cohort 1 admission module outputs.
#[cfg(feature = "native-game")]
pub struct CohortOneAdmission {
    pub registration: registration::read::VerifiedRegistration,
    pub identities: identities::read::ValidatedIdentities,
    pub mana: mana::read::ManaAdmissionInput,
    pub casting: casting::read::CastingAdmissionInput,
    pub characteristics: characteristics::read::CharacteristicsAdmission,
    pub combat: combat::read::CombatAdmissionInput,
    pub events: events::read::EventsAdmissionInput,
    pub entry: entry::read::EntryAdmissionInput,
    pub abilities: abilities::read::AbilitiesAdmissionInput,
    pub schedule: schedule::read::ScheduleAdmissionInput,
}
