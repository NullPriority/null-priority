//! Typed game designations stored by the canonical State owner.

use crate::game::state::{SeatId, State, StateError};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DesignationState {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    monarch: Option<SeatId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct DesignationChange {
    previous: Option<SeatId>,
    current: Option<SeatId>,
}

impl DesignationChange {
    pub(crate) fn previous(self) -> Option<SeatId> {
        self.previous
    }

    pub(crate) fn current(self) -> Option<SeatId> {
        self.current
    }
}

impl DesignationState {
    pub(crate) fn monarch(&self) -> Option<SeatId> {
        self.monarch
    }

    pub(crate) fn apply(&mut self, change: DesignationChange) -> Result<(), StateError> {
        if self.monarch != change.previous() || change.previous() == change.current() {
            return Err(StateError::InvalidMutation(
                "monarch holder changed before commit",
            ));
        }
        self.monarch = change.current();
        Ok(())
    }

    pub(crate) fn validate(&self, state: &State) -> Result<(), StateError> {
        if let Some(seat) = self.monarch {
            if !state.player(seat)?.in_game {
                return Err(StateError::InvalidSnapshot(
                    "monarch names a departed seat",
                ));
            }
        }
        Ok(())
    }
}
