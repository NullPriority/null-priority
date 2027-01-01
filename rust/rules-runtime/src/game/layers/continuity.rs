//! Recorded transitions for conditionally lasting sources.

use serde::{Deserialize, Serialize};

use super::facts::battlefield_card;
use super::modifiers::Duration;
use crate::game::state::{Card, ObjectRef, SeatId, State, StateError};
use crate::game::wire::{Error, ErrorCode};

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

    pub(super) fn phase_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_epoch == captured.phase_epoch
    }

    pub fn control_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_continues(captured) && self.control_epoch == captured.control_epoch
    }

    pub fn tap_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_continues(captured) && self.untap_epoch == captured.untap_epoch
    }
}

pub(super) fn card_control_continues(
    card: &Card,
    captured: SourceContinuitySnapshot,
    missing_receipt: &'static str,
) -> Result<bool, Error> {
    card.source_continuity
        .map(|history| history.control_continues(captured))
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, missing_receipt))
}

pub(super) fn battlefield_control_continues(
    state: &State,
    source: ObjectRef,
    controller: SeatId,
    captured: SourceContinuitySnapshot,
    missing_receipt: &'static str,
) -> Result<bool, Error> {
    let Some(card) = battlefield_card(state, source)? else {
        return Ok(false);
    };
    if card.controller != controller {
        return Ok(false);
    }
    card_control_continues(card, captured, missing_receipt)
}

/// Evaluate whether a source-bound `Duration` remains active given recorded continuity epochs.
/// Returns an error for durations that are not governed by source continuity.
pub fn source_continuity_holds(
    duration: Duration,
    history: SourceContinuityHistory,
    captured: SourceContinuitySnapshot,
) -> Result<bool, Error> {
    match duration {
        Duration::WhileSourcePresent
        | Duration::UntilSourceLeaves
        | Duration::UntilSourceBattlefieldExit => Ok(history.phase_continues(captured)),
        Duration::UntilSourceControlChanges => Ok(history.control_continues(captured)),
        Duration::UntilSourceLeavesOrUntaps => Ok(history.tap_continues(captured)),
        Duration::UntilSourceControlChangesOrUntaps => {
            Ok(history.control_continues(captured) && history.tap_continues(captured))
        }
        Duration::UntilEndOfTurn
        | Duration::UntilEndOfCombat
        | Duration::UntilNextUpkeep
        | Duration::UntilEndOfGame
        | Duration::UntilNextTurn
        | Duration::UntilControllerNextTurn { .. }
        | Duration::DungeonRoomUntilControllerNextTurn { .. }
        | Duration::UntilPlayersNextTurn { .. }
        | Duration::UntilEndOfNextTurn
        | Duration::UntilRecipientControllerUntap
        | Duration::UntilControlChange
        | Duration::ZoneObject
        | Duration::UntilUnattached
        | Duration::UntilBoundSourceUntaps { .. }
        | Duration::UntilSuspendControlChanges { .. }
        | Duration::UntilBoundLandSourceLeaves { .. } => Err(Error::new(
            ErrorCode::InvalidState,
            "duration is not governed by source continuity",
        )),
    }
}
