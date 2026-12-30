//! Recorded transitions for conditionally lasting sources.

use serde::{Deserialize, Serialize};

use crate::game::state::StateError;

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceContinuitySnapshot {
    pub control_epoch: u64,
    pub untap_epoch: u64,
    pub phase_epoch: u64,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceContinuityHistory {
    pub control_epoch: u64,
    pub untap_epoch: u64,
    pub phase_epoch: u64,
    pub last_control_timestamp: u64,
    pub last_tap_timestamp: u64,
    pub last_phase_in_timestamp: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SourceTransition {
    ControlChanged,
    Tapped,
    Untapped,
    PhasedOut,
    PhasedIn,
}

impl SourceContinuityHistory {
    pub fn snapshot(self) -> SourceContinuitySnapshot {
        SourceContinuitySnapshot {
            control_epoch: self.control_epoch,
            untap_epoch: self.untap_epoch,
            phase_epoch: self.phase_epoch,
        }
    }

    /// Apply an already observed transition at the State-owned clock.
    pub fn observed(mut self, transition: SourceTransition, timestamp: u64) -> Result<Self, StateError> {
        let increment = |epoch: u64| epoch.checked_add(1).ok_or(StateError::Limit("source continuity epoch"));
        match transition {
            SourceTransition::ControlChanged => {
                self.control_epoch = increment(self.control_epoch)?;
                self.last_control_timestamp = timestamp;
            }
            SourceTransition::Tapped => self.last_tap_timestamp = timestamp,
            SourceTransition::Untapped => self.untap_epoch = increment(self.untap_epoch)?,
            SourceTransition::PhasedOut => self.phase_epoch = increment(self.phase_epoch)?,
            SourceTransition::PhasedIn => self.last_phase_in_timestamp = timestamp,
        }
        Ok(self)
    }

    pub fn control_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_epoch == captured.phase_epoch && self.control_epoch == captured.control_epoch
    }

    pub fn tap_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_epoch == captured.phase_epoch && self.untap_epoch == captured.untap_epoch
    }
}
