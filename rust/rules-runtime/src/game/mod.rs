//! One authoritative game shared by the standalone runner and host adapters.

pub mod actions;
pub mod artifacts;
pub mod attachments;
pub mod combat;
pub mod effects;
pub mod events;
pub mod layers;
pub mod policy;
#[cfg(feature = "native-profile")]
pub mod profile;
pub mod sba;
pub mod scheduler;
pub mod state;
pub mod view;
pub mod wire;

use std::sync::Arc;

pub use artifacts::Catalog;
pub use scheduler::{PriorityEdit, PriorityEditReceipt, PriorityStatus};
use state::{DeckSetup, Fixture, RegisteredMatchSetup, SeatId, Snapshot, State};
pub use view::Observation;
use wire::Decision;
pub use wire::{Command, Error, ErrorCode, PaymentQuoteRequest, Transition, Viewer};

pub struct Game {
    catalog: Arc<Catalog>,
    state: State,
}

impl Game {
    pub fn create(catalog: Arc<Catalog>, setup: DeckSetup) -> Result<Self, Error> {
        let state = State::new(&catalog, setup)?;
        Self::initialize(catalog, state)
    }

    /// Starts a match from exact typed deck registrations in the chosen catalog.
    pub fn create_registered(
        catalog: Arc<Catalog>,
        setup: RegisteredMatchSetup,
    ) -> Result<Self, Error> {
        let state = State::new_registered(&catalog, setup)?;
        Self::initialize(catalog, state)
    }

    fn initialize(catalog: Arc<Catalog>, mut state: State) -> Result<Self, Error> {
        scheduler::initialize(&catalog, &mut state)?;
        Ok(Self { catalog, state })
    }

    pub fn from_checked_fixture(catalog: Arc<Catalog>, fixture: Fixture) -> Result<Self, Error> {
        let mut state = State::from_fixture(&catalog, fixture)?;
        scheduler::initialize_fixture(&catalog, &mut state)?;
        Ok(Self { catalog, state })
    }

    pub fn snapshot(&self) -> Snapshot {
        self.state.snapshot(self.catalog.fingerprint())
    }

    /// Borrows the authoritative state for trusted record codecs.
    pub fn trusted_state(&self) -> &State {
        &self.state
    }

    /// Retires a game into its trusted checkpoint without copying its state.
    pub fn into_snapshot(self) -> Snapshot {
        self.state.into_snapshot(self.catalog.fingerprint())
    }

    pub fn restore(catalog: Arc<Catalog>, snapshot: Snapshot) -> Result<Self, Error> {
        let state = snapshot.restore(&catalog)?;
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

    /// Reads the exact native clock for trusted record codecs.
    pub fn priority_clock(&self) -> crate::priority::yield_policy::WindowTime {
        scheduler::priority_window_clock(&self.state)
    }

    pub fn priority_status(&self, viewer: Viewer) -> Result<PriorityStatus, Error> {
        scheduler::priority_status(&self.state, priority_actor(viewer)?)
    }

    pub fn edit_priority(
        &mut self,
        viewer: Viewer,
        edit: &PriorityEdit,
    ) -> Result<PriorityEditReceipt, Error> {
        let seat = priority_actor(viewer)?;
        self.stage_administration(|_, state| scheduler::edit_priority(state, seat, edit))
    }

    /// Rebinds temporary control authority after a trusted host restores a verified ancestor.
    pub fn fork_timeline(&mut self, epoch: u64) -> Result<(), Error> {
        self.stage_administration(|catalog, state| {
            scheduler::fork_timeline(state, epoch)?;
            scheduler::validate_restored(catalog, state)
        })
    }

    fn stage_administration<R>(
        &mut self,
        apply: impl FnOnce(&Catalog, &mut State) -> Result<R, Error>,
    ) -> Result<R, Error> {
        let revision = self.state.revision();
        let mut transaction = self.state.stage_transaction();
        let staged = transaction.state_mut();
        let result = apply(&self.catalog, staged)?;
        if staged.revision() != revision {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Administrative update changed the game revision",
            ));
        }
        transaction.commit();
        Ok(result)
    }

    pub fn observe(&self, viewer: Viewer) -> Result<Observation, Error> {
        #[cfg(feature = "native-profile")]
        let _profile = profile::scope("game.observe");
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

    /// Returns possible extensions to a partial payment for the current actor.
    pub fn quote_payment(
        &self,
        viewer: Viewer,
        request: &PaymentQuoteRequest,
    ) -> Result<actions::PaymentQuote, Error> {
        #[cfg(feature = "native-profile")]
        let _profile = profile::scope("game.quote_payment");
        let Viewer::Seat(seat) = viewer else {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "A player seat is required to quote payment",
            ));
        };
        scheduler::quote_payment(&self.catalog, &self.state, seat, request)
    }

    pub fn event_page(
        &self,
        viewer: Viewer,
        after: u64,
        limit: usize,
        newest: bool,
        before: Option<u64>,
    ) -> Result<view::events::EventPage, Error> {
        view::events::page(
            &self.catalog,
            &self.state,
            viewer,
            after,
            limit,
            newest,
            before,
        )
    }

    pub fn submit(&mut self, command: &Command) -> Result<Transition, Error> {
        self.submit_staged(command, None)
    }

    fn submit_staged(
        &mut self,
        command: &Command,
        issued: Option<&Decision>,
    ) -> Result<Transition, Error> {
        #[cfg(feature = "native-profile")]
        let _profile = profile::scope("game.submit");
        scheduler::validate_command_header(&self.state, command)?;
        // Move the committed journal into staging. The transaction restores the
        // old history and rules state on rejection.
        let mut transaction = {
            #[cfg(feature = "native-profile")]
            let _profile = profile::scope("game.stage_state");
            self.state.stage_transaction()
        };
        let staged = transaction.state_mut();
        let transition = match issued {
            Some(issued) => scheduler::submit_issued(&self.catalog, staged, command, issued),
            None => scheduler::submit(&self.catalog, staged, command),
        }?;
        if transition.revision != staged.revision() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Transition revision differs from staged state",
            ));
        }
        transaction.commit();
        Ok(transition)
    }

    /// Routes one trusted policy step through the same command and view owners.
    pub fn submit_pilot(
        &mut self,
        seat: SeatId,
        policy: &mut policy::Policy,
    ) -> Result<Option<Transition>, policy::PilotError> {
        Ok(self
            .submit_pilot_with_command(seat, policy)?
            .map(|(_, transition)| transition))
    }

    /// Returns the accepted command for a trusted replay writer.
    pub fn submit_pilot_with_command(
        &mut self,
        seat: SeatId,
        policy: &mut policy::Policy,
    ) -> Result<Option<(Command, Transition)>, policy::PilotError> {
        use policy::PilotError;

        #[cfg(feature = "native-profile")]
        let _profile = profile::scope("game.pilot");
        if policy.seat() != seat {
            return Err(PilotError::Authority(Error::new(
                ErrorCode::ForeignPilot,
                "Policy seat differs from the routed seat",
            )));
        }
        if self.decision_owner() != Some(seat) {
            return Ok(None);
        }
        let mut observation = self
            .observe(Viewer::Seat(seat))
            .map_err(PilotError::Observation)?;
        if policy.needs_action_advice() {
            view::populate_policy_advice(&self.catalog, &self.state, &mut observation)
                .map_err(PilotError::Observation)?;
        }
        if policy.needs_tactical_advice() {
            view::populate_tactical_advice(&self.catalog, &self.state, &mut observation)
                .map_err(PilotError::Observation)?;
        }
        let pick = if policy.needs_continuation_advice() {
            view::populate_continuation_advice(&self.catalog, &self.state, &mut observation);
            if policy.needs_extended_continuations() {
                view::populate_kicked_entry_advice(&self.catalog, &self.state, &mut observation);
            }
            policy.propose_with_quote(&observation, |request| {
                self.quote_payment(Viewer::Seat(seat), request)
            })?
        } else {
            policy.propose(&observation).map_err(PilotError::Policy)?
        };
        let Some(pick) = pick else {
            return Ok(None);
        };
        // This observation was created inside the same exclusive Game borrow.
        let issued = observation.decision.as_ref().ok_or_else(|| {
            PilotError::Observation(Error::new(
                ErrorCode::InvalidState,
                "Pilot command has no issued decision",
            ))
        })?;
        let transition = self
            .submit_staged(&pick.command, Some(issued))
            .map_err(PilotError::Authority)?;
        let command = policy.record(pick);
        Ok(Some((command, transition)))
    }
}

fn priority_actor(viewer: Viewer) -> Result<SeatId, Error> {
    match viewer {
        Viewer::Seat(seat) => Ok(seat),
        Viewer::Spectator => Err(Error::new(
            ErrorCode::ForeignPilot,
            "A player seat is required for priority controls",
        )),
    }
}
