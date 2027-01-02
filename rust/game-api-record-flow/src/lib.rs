//! Cohort 2 Game Record v3 flow continuation admission and application modules
//! (`null-priority-record-flow`).
//!
//! - **Owns**: The 7 flow continuation modules (`opening`, `turns`, `priority`,
//!   `stack`, `decisions`, `triggers`, `history`).
//! - **Consumers**: `null-priority-game-api`.
//! - **Permitted dependencies**: `np-rules-native`,
//!   `null-priority-record-codec`, `null-priority-record-cohort1`, `serde`,
//!   `serde_json`.
//! - **Invariants**: No `pyo3` or `null-priority-game-api` dependency; exact
//!   preservation of v3 wire error kinds, messages, and serde contracts.
//! - **Exact focused tests**:
//!   `cargo +1.101.0 test -p null-priority-record-flow --features test-support`

#[cfg(feature = "native-game")]
pub mod opening {
    pub mod read;
    pub mod apply;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod turns {
    pub mod read;
    pub mod apply;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod priority {
    pub mod read;
    pub mod apply;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod stack {
    pub mod read;
    pub mod apply;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod decisions {
    pub mod read;
    pub mod apply;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod triggers {
    pub mod read;
    pub mod apply;
    #[cfg(test)]
    mod tests;
}

#[cfg(feature = "native-game")]
pub mod history {
    pub mod read;
    pub mod apply;
    #[cfg(test)]
    mod tests;
}
