//! Typed bodies of source-independent abilities on the ordinary stack.

use super::designations::{
    DayNightChange, DayNightDesignation, DesignationChange, DesignationState, TransformOutcome,
    TransformTracker, compute_day_night_transition, sync_daybound_nightbound,
};
use super::{effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum IntrinsicRule {
    MonarchDraw,
    AcquireMonarch { player: SeatId },
    DayNightCheck,
    SetDayNight { designation: DayNightDesignation },
}

impl IntrinsicRule {
    pub fn label(self) -> &'static str {
        match self {
            Self::MonarchDraw => "Monarch draw",
            Self::AcquireMonarch { .. } => "Monarch transfer",
            Self::DayNightCheck => "Day/night transition check",
            Self::SetDayNight {
                designation: DayNightDesignation::Day,
            } => "Become day",
            Self::SetDayNight {
                designation: DayNightDesignation::Night,
            } => "Become night",
        }
    }

    pub const fn is_monarch_rule(self) -> bool {
        matches!(self, Self::MonarchDraw | Self::AcquireMonarch { .. })
    }

    pub const fn is_day_night_rule(self) -> bool {
        matches!(self, Self::DayNightCheck | Self::SetDayNight { .. })
    }

    pub const fn target_seat(self) -> Option<SeatId> {
        match self {
            Self::AcquireMonarch { player } => Some(player),
            Self::MonarchDraw | Self::DayNightCheck | Self::SetDayNight { .. } => None,
        }
    }

    pub(crate) fn validate(self, state: &State) -> Result<(), Error> {
        if let Self::AcquireMonarch { player } = self {
            if !state
                .player(player)
                .is_ok_and(|candidate| candidate.in_game)
            {
                return Err(invalid_state(
                    "intrinsic monarch transfer targets a departed or unknown seat",
                ));
            }
        }
        Ok(())
    }

    /// Execute a monarch intrinsic rule against the authoritative `State` and
    /// `DesignationState`. Returns `true` when state changed (card drawn or
    /// monarch holder changed).
    pub(crate) fn execute_monarch(
        self,
        state: &mut State,
        catalog: &Catalog,
        designations: &mut DesignationState,
        entry: Option<&StackEntry>,
    ) -> Result<bool, Error> {
        self.validate(state)?;
        match self {
            Self::MonarchDraw => {
                let Some(monarch) = designations.monarch() else {
                    return Ok(false);
                };
                if !state.player(monarch)?.in_game {
                    return Err(invalid_state("monarch names a departed seat"));
                }
                let drawn = state.draw(monarch, 1).map_err(|error| match entry {
                    Some(active) => effect_error(active, error),
                    None => Error::from(error),
                })?;
                if drawn.is_empty() {
                    return Ok(false);
                }
                events::publish_committed_draw(
                    state,
                    catalog,
                    monarch,
                    events::DrawMode::DuringPlay,
                )
                .map_err(|error| match entry {
                    Some(active) => effect_error(active, error),
                    None => Error::from(error),
                })?;
                Ok(true)
            }
            Self::AcquireMonarch { player } => {
                if designations.monarch() == Some(player) {
                    return Ok(false);
                }
                let change = DesignationChange::new(designations.monarch(), Some(player));
                designations
                    .apply_monarch(state, change)
                    .map_err(|error| match entry {
                        Some(active) => effect_error(active, error),
                        None => Error::from(error),
                    })?;
                Ok(true)
            }
            Self::DayNightCheck | Self::SetDayNight { .. } => Err(invalid_state(
                "day/night intrinsic rule requires execute_day_night",
            )),
        }
    }

    /// Execute a day/night intrinsic rule and transform all matching tracked
    /// daybound/nightbound permanents in place (CR 702.145 / CR 730).
    pub(crate) fn execute_day_night(
        self,
        state: &mut State,
        catalog: &Catalog,
        designations: &mut DesignationState,
        tracker: &mut TransformTracker,
        previous_active_spells_cast: u32,
    ) -> Result<Vec<TransformOutcome>, Error> {
        let change = match self {
            Self::DayNightCheck => {
                compute_day_night_transition(designations.day_night(), previous_active_spells_cast)
            }
            Self::SetDayNight { designation } => {
                (designations.day_night() != Some(designation))
                    .then(|| DayNightChange::new(designations.day_night(), designation))
            }
            Self::MonarchDraw | Self::AcquireMonarch { .. } => {
                return Err(invalid_state(
                    "monarch intrinsic rule requires execute_monarch",
                ));
            }
        };
        let Some(change) = change else {
            return Ok(Vec::new());
        };
        designations.apply_day_night(change)?;
        sync_daybound_nightbound(state, catalog, designations, tracker)
    }
}
