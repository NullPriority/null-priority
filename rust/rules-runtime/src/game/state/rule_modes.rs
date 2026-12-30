//! State-affecting dimensions of the immutable native rules profile.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ControlHistoryMode {
    LegacyUnstamped,
    AcquisitionTimestamps,
    Continuity,
}

impl ControlHistoryMode {
    pub const fn records_acquisition_timestamps(self) -> bool {
        !matches!(self, Self::LegacyUnstamped)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryKnowledgeMode {
    Legacy,
    ScopedRemainder,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PermanentEntryIdentityMode {
    Legacy,
    ExactArrival,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterTimestampSemantics {
    Unstamped,
    KeywordOnly,
    AllCounters,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StateRuleModes {
    pub control_history: ControlHistoryMode,
    pub library_knowledge: LibraryKnowledgeMode,
    pub permanent_entry_identity: PermanentEntryIdentityMode,
    pub counter_timestamps: CounterTimestampSemantics,
}

impl Default for StateRuleModes {
    fn default() -> Self {
        Self::established()
    }
}

impl StateRuleModes {
    pub const fn established() -> Self {
        Self {
            control_history: ControlHistoryMode::AcquisitionTimestamps,
            library_knowledge: LibraryKnowledgeMode::ScopedRemainder,
            permanent_entry_identity: PermanentEntryIdentityMode::ExactArrival,
            counter_timestamps: CounterTimestampSemantics::Unstamped,
        }
    }

    pub const fn current() -> Self {
        Self {
            control_history: ControlHistoryMode::Continuity,
            library_knowledge: LibraryKnowledgeMode::ScopedRemainder,
            permanent_entry_identity: PermanentEntryIdentityMode::ExactArrival,
            counter_timestamps: CounterTimestampSemantics::AllCounters,
        }
    }
}
