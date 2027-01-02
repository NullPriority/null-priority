//! Budgeted, resumable decision-engine seam over the authoritative `Game`.
//!
//! `Driver` wraps a committed `Game` alongside optional staged in-flight
//! scheduler work so callers can bound automatic work per call, persist and
//! restore mid-transition checkpoints, and fork deterministic branches without
//! ever exposing staged state or corrupting the last committed boundary.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use std::sync::Arc;

use serde::{Deserialize, Serialize};

use super::Game;
use super::artifacts::Catalog;
use super::events::{self, EventId};
use super::scheduler::{self, DRIVE_GUARD_LIMIT, DriveOutcome, Work};
use super::state::{GameResult, RegisteredMatchSetup, SeatId, Snapshot, State};
use super::view::Observation;
use super::wire::{Command, DecisionId, Error, ErrorCode, OfferId, Transition, Viewer};

/// Format version for `DriverSnapshot`, versioned separately from Game Record v3.
pub const DRIVER_SNAPSHOT_VERSION: u32 = 1;

/// Work budget passed to `advance` and `apply_decision`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Budget {
    pub work_units: u32,
}

/// Stable boundary or budget exhaustion returned by `Driver`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Stop {
    Decision {
        actor: SeatId,
        id: DecisionId,
        revision: u64,
    },
    Terminal(GameResult),
    Exhausted {
        used: u32,
    },
}

/// Progress produced by one `advance` or `apply_decision` call.
#[derive(Clone, Debug)]
pub struct Progress {
    pub stop: Stop,
    pub used: u32,
    pub committed: Option<Transition>,
}

/// Distinguishes caller-correctable command rejections from internal faults.
#[derive(Clone, Debug)]
pub enum StepError {
    Rejected(Error),
    Fault(Error),
}

/// Serializable checkpoint of a committed `Game` and optional in-flight work.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DriverSnapshot {
    pub version: u32,
    pub committed: Snapshot,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pending: Option<PendingSnapshot>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct PendingSnapshot {
    staged: Snapshot,
    work: Work,
    guard_used: u32,
    revision: u64,
    event_cursor: EventId,
    command_pilot: SeatId,
    command_expected_revision: u64,
    command_decision_id: DecisionId,
    command_offer_id: OfferId,
}

#[derive(Clone, Debug)]
struct InFlight {
    staged: State,
    work: Work,
    guard_used: u32,
    revision: u64,
    event_cursor: EventId,
    command_pilot: SeatId,
    command_expected_revision: u64,
    command_decision_id: DecisionId,
    command_offer_id: OfferId,
}

/// Authoritative game driver supporting budgeted stepping, snapshot/restore, and forking.
pub struct Driver {
    game: Game,
    pending: Option<InFlight>,
}

pub trait DecisionEngine: Sized {
    fn create(catalog: Arc<Catalog>, setup: RegisteredMatchSetup) -> Result<Self, Error>;
    fn reset(&mut self, setup: RegisteredMatchSetup) -> Result<(), Error>;
    fn advance(&mut self, budget: Budget) -> Result<Progress, StepError>;
    fn observe(&self, seat: SeatId) -> Result<Observation, Error>;
    fn apply_decision(
        &mut self,
        seat: SeatId,
        cmd: &Command,
        budget: Budget,
    ) -> Result<Progress, StepError>;
    fn snapshot(&self) -> DriverSnapshot;
    fn restore(
        catalog: Arc<Catalog>,
        save: DriverSnapshot,
        anchor: Option<&Game>,
    ) -> Result<Self, Error>;
    fn fork(&self) -> Result<Self, Error>;
}

impl Driver {
    /// Wraps an already-initialized authoritative `Game` at its committed boundary.
    pub fn from_game(game: Game) -> Self {
        Self {
            game,
            pending: None,
        }
    }

    /// Borrows the last committed `Game`. Never exposes staged in-flight state.
    pub fn game(&self) -> &Game {
        &self.game
    }

    /// Returns true while a decision has been staged and has not yet settled.
    pub fn is_exhausted(&self) -> bool {
        self.pending.is_some()
    }

    /// Cumulative scheduler guard steps consumed by the staged transition, if any.
    pub fn pending_guard_used(&self) -> Option<u32> {
        self.pending.as_ref().map(|pending| pending.guard_used)
    }

    fn stable_stop(state: &State) -> Result<Stop, Error> {
        if let Some(result) = state.result() {
            return Ok(Stop::Terminal(result));
        }
        if let Some(pending) = state.scheduler.pending.as_ref() {
            return Ok(Stop::Decision {
                actor: pending.actor,
                id: pending.id,
                revision: state.revision(),
            });
        }
        Err(Error::new(
            ErrorCode::InvalidState,
            "Committed game has neither a pending decision nor a terminal result",
        ))
    }

    fn classify_stage_error(error: Error) -> StepError {
        match error.code {
            ErrorCode::StaleRevision
            | ErrorCode::StaleDecision
            | ErrorCode::ForeignPilot
            | ErrorCode::UnknownOffer
            | ErrorCode::InvalidSelection
            | ErrorCode::IllegalAction
            | ErrorCode::TerminalGame => StepError::Rejected(error),
            ErrorCode::InvalidState
            | ErrorCode::InvalidArtifact
            | ErrorCode::UnsupportedCapability => StepError::Fault(error),
        }
    }

    fn restore_pending(
        catalog: &Catalog,
        committed: &Game,
        pending: PendingSnapshot,
        anchor: Option<&Game>,
    ) -> Result<InFlight, Error> {
        if pending.guard_used > DRIVE_GUARD_LIMIT {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver pending guard count exceeds the scheduler limit",
            ));
        }
        let expected_revision = committed.state.revision();
        if pending.command_expected_revision != expected_revision {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver pending command revision differs from committed state",
            ));
        }
        if Some(pending.revision) != expected_revision.checked_add(1) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver pending target revision differs from committed successor",
            ));
        }
        if committed.state.result().is_some() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver pending work cannot coexist with a terminal committed game",
            ));
        }
        let Some(committed_decision) = committed.state.scheduler.pending.as_ref() else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver pending work has no committed decision origin",
            ));
        };
        if committed_decision.id != pending.command_decision_id
            || committed_decision.actor != pending.command_pilot
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver pending command identity differs from committed decision",
            ));
        }
        let staged = match anchor {
            Some(anchor) => pending
                .staged
                .restore_with_stock_anchor(catalog, &anchor.state),
            None => pending.staged.restore(catalog),
        }?;
        if staged.revision() != pending.revision {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver staged snapshot revision differs from pending target revision",
            ));
        }
        if staged.scheduler.pending.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver staged snapshot unexpectedly holds an issued decision",
            ));
        }
        if staged.result().is_some() && !matches!(pending.work, Work::Done) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver staged terminal state does not match pending Work::Done",
            ));
        }
        let committed_tail = events::tail(&committed.state);
        if pending.event_cursor < committed_tail || events::tail(&staged) < pending.event_cursor {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Driver pending event cursor is inconsistent with journal history",
            ));
        }
        Ok(InFlight {
            staged,
            work: pending.work,
            guard_used: pending.guard_used,
            revision: pending.revision,
            event_cursor: pending.event_cursor,
            command_pilot: pending.command_pilot,
            command_expected_revision: pending.command_expected_revision,
            command_decision_id: pending.command_decision_id,
            command_offer_id: pending.command_offer_id,
        })
    }
}

impl DecisionEngine for Driver {
    fn create(catalog: Arc<Catalog>, setup: RegisteredMatchSetup) -> Result<Self, Error> {
        let game = Game::create_registered(catalog, setup)?;
        Ok(Self::from_game(game))
    }

    fn reset(&mut self, setup: RegisteredMatchSetup) -> Result<(), Error> {
        let next = Game::create_registered(Arc::clone(&self.game.catalog), setup)?;
        self.game = next;
        self.pending = None;
        Ok(())
    }

    fn advance(&mut self, budget: Budget) -> Result<Progress, StepError> {
        if self.pending.is_none() {
            let stop = Self::stable_stop(&self.game.state).map_err(StepError::Fault)?;
            return Ok(Progress {
                stop,
                used: 0,
                committed: None,
            });
        }
        if budget.work_units == 0 {
            return Ok(Progress {
                stop: Stop::Exhausted { used: 0 },
                used: 0,
                committed: None,
            });
        }
        let mut in_flight = self.pending.take().expect("pending work verified above");
        match scheduler::drive_budgeted(
            &self.game.catalog,
            &mut in_flight.staged,
            in_flight.work,
            budget.work_units,
            &mut in_flight.guard_used,
        ) {
            Ok((DriveOutcome::Suspended(next_work), used)) => {
                in_flight.work = next_work;
                self.pending = Some(in_flight);
                Ok(Progress {
                    stop: Stop::Exhausted { used },
                    used,
                    committed: None,
                })
            }
            Ok((DriveOutcome::Settled, used)) => {
                if in_flight.staged.revision() != in_flight.revision {
                    return Err(StepError::Fault(Error::new(
                        ErrorCode::InvalidState,
                        "Transition revision differs from staged state",
                    )));
                }
                if let Err(error) = in_flight.staged.verify_stock_chance_progress() {
                    return Err(StepError::Fault(error.into()));
                }
                if let Err(error) =
                    scheduler::validate_restored(&self.game.catalog, &in_flight.staged)
                {
                    return Err(StepError::Fault(error));
                }
                let stop = Self::stable_stop(&in_flight.staged).map_err(StepError::Fault)?;
                let transition = Transition {
                    revision: in_flight.revision,
                    events: events::events_after(&in_flight.staged, in_flight.event_cursor)
                        .to_vec(),
                };
                self.game.state = in_flight.staged;
                Ok(Progress {
                    stop,
                    used,
                    committed: Some(transition),
                })
            }
            Err(error) => {
                // `self.pending` is already cleared; `self.game` remains the exact rollback base.
                Err(StepError::Fault(error))
            }
        }
    }

    fn observe(&self, seat: SeatId) -> Result<Observation, Error> {
        let mut observation = self.game.observe(Viewer::Seat(seat))?;
        if self.pending.is_some() {
            observation.decision = None;
            observation.decision_role = None;
            observation.opening_decision = None;
        }
        Ok(observation)
    }

    fn apply_decision(
        &mut self,
        seat: SeatId,
        cmd: &Command,
        budget: Budget,
    ) -> Result<Progress, StepError> {
        if self.pending.is_some() {
            return Err(StepError::Rejected(Error::new(
                ErrorCode::IllegalAction,
                "A decision transition is already in progress; call advance first",
            )));
        }
        if cmd.pilot != seat {
            return Err(StepError::Rejected(Error::new(
                ErrorCode::ForeignPilot,
                "Command pilot differs from the authenticated seat",
            )));
        }
        scheduler::validate_command_header(&self.game.state, cmd).map_err(StepError::Rejected)?;
        let mut staged = self.game.state.clone();
        let staged_response = scheduler::stage_response(&self.game.catalog, &mut staged, cmd)
            .map_err(Self::classify_stage_error)?;
        self.pending = Some(InFlight {
            staged,
            work: staged_response.work,
            guard_used: 0,
            revision: staged_response.revision,
            event_cursor: staged_response.event_cursor,
            command_pilot: cmd.pilot,
            command_expected_revision: cmd.expected_revision,
            command_decision_id: cmd.decision_id,
            command_offer_id: cmd.offer_id,
        });
        self.advance(budget)
    }

    fn snapshot(&self) -> DriverSnapshot {
        let fingerprint = self.game.catalog.fingerprint();
        DriverSnapshot {
            version: DRIVER_SNAPSHOT_VERSION,
            committed: self.game.snapshot(),
            pending: self.pending.as_ref().map(|in_flight| PendingSnapshot {
                staged: in_flight.staged.snapshot(fingerprint),
                work: in_flight.work.clone(),
                guard_used: in_flight.guard_used,
                revision: in_flight.revision,
                event_cursor: in_flight.event_cursor,
                command_pilot: in_flight.command_pilot,
                command_expected_revision: in_flight.command_expected_revision,
                command_decision_id: in_flight.command_decision_id,
                command_offer_id: in_flight.command_offer_id,
            }),
        }
    }

    fn restore(
        catalog: Arc<Catalog>,
        save: DriverSnapshot,
        anchor: Option<&Game>,
    ) -> Result<Self, Error> {
        if save.version != DRIVER_SNAPSHOT_VERSION {
            return Err(Error::new(
                ErrorCode::InvalidState,
                format!(
                    "Unsupported driver snapshot version {}; expected {}",
                    save.version, DRIVER_SNAPSHOT_VERSION
                ),
            ));
        }
        let committed = match anchor {
            Some(anchor) => Game::restore_with_verified_stock_anchor(
                Arc::clone(&catalog),
                save.committed,
                anchor,
            )?,
            None => Game::restore(Arc::clone(&catalog), save.committed)?,
        };
        let pending = save
            .pending
            .map(|pending| Self::restore_pending(&catalog, &committed, pending, anchor))
            .transpose()?;
        Ok(Self {
            game: committed,
            pending,
        })
    }

    fn fork(&self) -> Result<Self, Error> {
        let save = self.snapshot();
        Self::restore(Arc::clone(&self.game.catalog), save, None)
    }
}
