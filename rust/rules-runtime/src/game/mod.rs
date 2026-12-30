//! One authoritative game shared by the standalone runner and host adapters.

pub mod actions;
pub mod artifacts;
pub mod combat;
pub mod effects;
pub mod events;
pub mod layers;
pub mod policy;
pub mod scheduler;
pub mod state;
pub mod view;
pub mod wire;

use std::sync::Arc;

pub use artifacts::Catalog;
use state::{DeckSetup, Fixture, SeatId, Snapshot, State, StateError};
pub use view::Observation;
pub use wire::{Command, Error, ErrorCode, Transition, Viewer};

pub struct Game {
    catalog: Arc<Catalog>,
    state: State,
}

impl Game {
    pub fn create(catalog: Arc<Catalog>, setup: DeckSetup) -> Result<Self, Error> {
        let mut state = State::new(&catalog, setup).map_err(state_error)?;
        scheduler::initialize(&catalog, &mut state)?;
        Ok(Self { catalog, state })
    }

    pub fn from_checked_fixture(catalog: Arc<Catalog>, fixture: Fixture) -> Result<Self, Error> {
        let mut state = State::from_fixture(&catalog, fixture).map_err(state_error)?;
        scheduler::initialize_fixture(&catalog, &mut state)?;
        Ok(Self { catalog, state })
    }

    pub fn snapshot(&self) -> Snapshot {
        self.state.snapshot(self.catalog.fingerprint())
    }

    pub fn restore(catalog: Arc<Catalog>, snapshot: Snapshot) -> Result<Self, Error> {
        let state = snapshot.restore(&catalog).map_err(state_error)?;
        scheduler::validate_restored(&catalog, &state)?;
        Ok(Self { catalog, state })
    }

    /// Identifies the actor for trusted callers without constructing an offer.
    pub fn decision_owner(&self) -> Option<SeatId> {
        scheduler::decision_owner(&self.state)
    }

    pub fn is_over(&self) -> bool {
        self.state.result().is_some()
    }

    pub fn observe(&self, viewer: Viewer) -> Result<Observation, Error> {
        let decision = match viewer {
            Viewer::Seat(seat) if self.decision_owner() == Some(seat) => {
                let decision = scheduler::decision(&self.catalog, &self.state)?;
                if decision
                    .as_ref()
                    .is_some_and(|pending| pending.actor != seat)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidState,
                        "Decision actor differs from its owner",
                    ));
                }
                decision
            }
            _ => None,
        };
        view::observe(&self.catalog, &self.state, viewer, decision)
    }

    pub fn event_page(
        &self,
        viewer: Viewer,
        after: u64,
        limit: usize,
        newest: bool,
        before: Option<u64>,
    ) -> Result<view::events::EventPage, Error> {
        view::events::page(&self.state, viewer, after, limit, newest, before)
    }

    pub fn submit(&mut self, command: &Command) -> Result<Transition, Error> {
        scheduler::validate_command_header(&self.state, command)?;
        // Stage the complete state once so an error drops prospective RNG,
        // events and continuations together. The immutable catalog is shared.
        let mut staged = self.state.clone();
        let transition = scheduler::submit(&self.catalog, &mut staged, command)?;
        if transition.revision != staged.revision() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Transition revision differs from staged state",
            ));
        }
        self.state = staged;
        Ok(transition)
    }
}

fn state_error(error: StateError) -> Error {
    match error {
        StateError::Unsupported(reason) => Error::unsupported("game.state", "native state", reason),
        StateError::Deck(error) => error,
        _ => Error::new(ErrorCode::InvalidState, error.to_string()),
    }
}
