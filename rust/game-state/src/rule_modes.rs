//! State-affecting dimensions of the immutable native rules profile.

use np_game_catalog::{
    rules_profile::{MarkerPresence, StateMarker},
    wire::Error,
};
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

    pub fn from_marker(presence: MarkerPresence) -> Result<Self, Error> {
        match presence {
            MarkerPresence::Absent => Ok(Self::LegacyUnstamped),
            MarkerPresence::Version(1) => Ok(Self::AcquisitionTimestamps),
            MarkerPresence::Version(2) => Ok(Self::Continuity),
            MarkerPresence::Null | MarkerPresence::Version(_) => {
                Err(unsupported(StateMarker::ControlHistoryVersion))
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryKnowledgeMode {
    Legacy,
    ScopedRemainder,
}

impl LibraryKnowledgeMode {
    pub fn from_marker(presence: MarkerPresence) -> Result<Self, Error> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Legacy),
            MarkerPresence::Version(1) => Ok(Self::ScopedRemainder),
            MarkerPresence::Null | MarkerPresence::Version(_) => {
                Err(unsupported(StateMarker::LibrarySelectionKnowledgeVersion))
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PermanentEntryIdentityMode {
    Legacy,
    ExactArrival,
}

impl PermanentEntryIdentityMode {
    pub fn from_marker(presence: MarkerPresence) -> Result<Self, Error> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Legacy),
            MarkerPresence::Version(1) => Ok(Self::ExactArrival),
            MarkerPresence::Null | MarkerPresence::Version(_) => {
                Err(unsupported(StateMarker::PermanentEntryIdentityVersion))
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterTimestampSemantics {
    Unstamped,
    KeywordOnly,
    AllCounters,
}

impl CounterTimestampSemantics {
    pub fn from_marker(presence: MarkerPresence) -> Result<Self, Error> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Unstamped),
            MarkerPresence::Version(1) => Ok(Self::KeywordOnly),
            MarkerPresence::Version(2) => Ok(Self::AllCounters),
            MarkerPresence::Null | MarkerPresence::Version(_) => {
                Err(unsupported(StateMarker::KeywordCounterTimestampVersion))
            }
        }
    }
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

    pub fn verified_stock(
        control_history: MarkerPresence,
        library_knowledge: MarkerPresence,
        permanent_entry_identity: MarkerPresence,
        counter_timestamps: MarkerPresence,
    ) -> Result<Self, Error> {
        Ok(Self {
            control_history: ControlHistoryMode::from_marker(control_history)?,
            library_knowledge: LibraryKnowledgeMode::from_marker(library_knowledge)?,
            permanent_entry_identity: PermanentEntryIdentityMode::from_marker(
                permanent_entry_identity,
            )?,
            counter_timestamps: CounterTimestampSemantics::from_marker(counter_timestamps)?,
        })
    }
}

fn unsupported(marker: StateMarker) -> Error {
    Error::unsupported(
        "rules.state_marker",
        marker.wire_name(),
        "Unsupported active state marker",
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn state_rule_modes_fail_closed_on_unknown_or_null_markers() {
        let modes = StateRuleModes::verified_stock(
            MarkerPresence::Version(2),
            MarkerPresence::Version(1),
            MarkerPresence::Version(1),
            MarkerPresence::Version(2),
        )
        .unwrap();
        assert_eq!(modes, StateRuleModes::current());

        let legacy = StateRuleModes::verified_stock(
            MarkerPresence::Absent,
            MarkerPresence::Absent,
            MarkerPresence::Absent,
            MarkerPresence::Absent,
        )
        .unwrap();
        assert_eq!(legacy.control_history, ControlHistoryMode::LegacyUnstamped);
        assert_eq!(legacy.library_knowledge, LibraryKnowledgeMode::Legacy);
        assert_eq!(
            legacy.permanent_entry_identity,
            PermanentEntryIdentityMode::Legacy
        );
        assert_eq!(
            legacy.counter_timestamps,
            CounterTimestampSemantics::Unstamped
        );

        for invalid in [
            MarkerPresence::Null,
            MarkerPresence::Version(0),
            MarkerPresence::Version(3),
        ] {
            assert!(ControlHistoryMode::from_marker(invalid).is_err());
            assert!(CounterTimestampSemantics::from_marker(invalid).is_err());
        }
        for invalid in [
            MarkerPresence::Null,
            MarkerPresence::Version(0),
            MarkerPresence::Version(2),
        ] {
            assert!(LibraryKnowledgeMode::from_marker(invalid).is_err());
            assert!(PermanentEntryIdentityMode::from_marker(invalid).is_err());
        }
    }
}
