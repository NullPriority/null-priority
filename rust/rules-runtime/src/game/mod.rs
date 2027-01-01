//! One authoritative game shared by the standalone runner and host adapters.

pub mod actions;
pub mod artifacts;
pub mod attachments;
pub mod authority;
pub mod combat;
pub mod diff_runner;
pub mod driver;
pub mod effects;
pub mod events;
pub mod layers;
pub mod policy;
#[cfg(feature = "native-profile")]
pub mod profile;
pub mod rules_profile;
pub mod sba;
pub mod scheduler;
pub mod state;
pub mod view;
pub mod wire;

use std::sync::Arc;

pub use artifacts::Catalog;
pub use driver::{
    Budget, DRIVER_SNAPSHOT_VERSION, DecisionEngine, Driver, DriverSnapshot, Progress, StepError,
    Stop,
};
pub use scheduler::{PriorityEdit, PriorityEditReceipt, PriorityStatus};
use state::{DeckSetup, Fixture, OrderedMatchSetup, RegisteredMatchSetup, SeatId, Snapshot, State};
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
        Self::initialize(catalog, state, scheduler::initialize)
    }

    /// Starts a match from exact typed deck registrations in the chosen catalog.
    pub fn create_registered(
        catalog: Arc<Catalog>,
        setup: RegisteredMatchSetup,
    ) -> Result<Self, Error> {
        let state = State::new_registered(&catalog, setup)?;
        Self::initialize(catalog, state, scheduler::initialize)
    }

    /// Resolves exact authorized physical rows before using the regular registered setup path.
    pub fn create_ordered(catalog: Arc<Catalog>, setup: OrderedMatchSetup) -> Result<Self, Error> {
        let registered = state::resolve_ordered_setup(&catalog, setup)?;
        Self::create_registered(catalog, registered)
    }

    /// Starts a fresh registered match from an independently verified stock deal.
    pub fn from_verified_stock_opening(
        catalog: Arc<Catalog>,
        setup: OrderedMatchSetup,
        origin: state::StockImportOrigin,
        modes: rules_profile::VerifiedStockRuleModes,
        proof: state::StockOpeningProof,
    ) -> Result<Self, Error> {
        let current = rules_profile::RulesProfile::for_catalog_schema(catalog.schema_version());
        if modes
            != (rules_profile::VerifiedStockRuleModes {
                state_modes: *current.state_modes(),
                combat_modes: *current.combat_modes(),
                scheduler_modes: *current.scheduler_modes(),
                action_modes: *current.action_modes(),
                layers_modes: *current.layers_modes(),
                token_modes: *current.token_modes(),
            })
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "stock opening rules differ from the registered profile",
            ));
        }
        let first = setup.first_player;
        let registered = state::resolve_ordered_setup(&catalog, setup)?;
        let state = State::new_verified_stock_registered(&catalog, registered, origin, proof)?;
        let game = Self::initialize(catalog, state, scheduler::initialize)?;
        game.state.verify_stock_opening_dealt()?;
        game.state.verify_stock_chance_progress()?;
        let scope = scheduler::opening_decision_scope(&game.state, first)?;
        let decision = scheduler::decision(&game.catalog, &game.state)?;
        if !scope.is_some_and(|scope| {
            scope.kind == scheduler::OpeningDecisionKind::Declare
                && scope.round == 1
                && scope.penalty == 0
                && !scope.simultaneous
        }) || !decision.is_some_and(|decision| {
            decision.actor == first
                && decision.revision == 0
                && decision.offers.len() == 2
                && decision.offers.iter().all(|offer| offer.choices.is_empty())
                && decision
                    .offers
                    .iter()
                    .any(|offer| offer.action == wire::Action::Keep)
                && decision
                    .offers
                    .iter()
                    .any(|offer| offer.action == wire::Action::Mulligan)
        }) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "stock opening decision scope differs",
            ));
        }
        Ok(game)
    }

    fn initialize(
        catalog: Arc<Catalog>,
        mut state: State,
        start_scheduler: fn(&Catalog, &mut State) -> Result<(), Error>,
    ) -> Result<Self, Error> {
        if catalog.schema_version() >= 6 {
            events::enable_event_time(&mut state)?;
        }
        start_scheduler(&catalog, &mut state)?;
        Ok(Self { catalog, state })
    }

    pub fn from_checked_fixture(catalog: Arc<Catalog>, fixture: Fixture) -> Result<Self, Error> {
        let state = State::from_fixture(&catalog, fixture)?;
        Self::initialize(catalog, state, scheduler::initialize_fixture)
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

    /// Admits a historical position prepared by the verified stock record reader.
    pub fn from_verified_stock_priority(
        catalog: Arc<Catalog>,
        candidate: state::legacy::LegacyPriorityCandidate,
        origin: state::StockImportOrigin,
        modes: rules_profile::VerifiedStockRuleModes,
    ) -> Result<Self, Error> {
        let profile = rules_profile::RulesProfile::for_verified_stock(modes);
        let state = State::from_verified_stock_priority(&catalog, candidate, profile, origin)?;
        scheduler::validate_restored(&catalog, &state)?;
        Ok(Self { catalog, state })
    }

    /// Reopens a native save against a game admitted from the same verified stock source.
    pub fn restore_with_verified_stock_anchor(
        catalog: Arc<Catalog>,
        snapshot: Snapshot,
        anchor: &Self,
    ) -> Result<Self, Error> {
        if catalog.fingerprint() != anchor.catalog.fingerprint() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Stock anchor catalog differs",
            ));
        }
        let state = snapshot.restore_with_stock_anchor(&catalog, &anchor.state)?;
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

    pub fn trace_page(
        &self,
        viewer: Viewer,
        after: u64,
        limit: usize,
        newest: bool,
        before: Option<u64>,
    ) -> Result<view::events::EventPage, Error> {
        view::events::trace_page(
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

    /// Checks a submitter's optional price assertion against the same live offer before committing.
    pub fn submit_with_declared_price(
        &mut self,
        command: &Command,
        declared_price: Option<actions::QuotedManaPrice>,
    ) -> Result<Transition, Error> {
        if self.state.config().strict_mana
            && let Some(declared_price) = declared_price
        {
            let quote = self.quote_payment(
                Viewer::Seat(command.pilot),
                &PaymentQuoteRequest {
                    expected_revision: command.expected_revision,
                    decision_id: command.decision_id,
                    offer_id: command.offer_id,
                    prefix: command.selection.clone(),
                },
            )?;
            if quote.price != Some(declared_price) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Declared price differs from the current authorized payment",
                ));
            }
        }
        self.submit(command)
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
        staged.verify_stock_chance_progress()?;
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
        Ok(self
            .submit_pilot_recorded(seat, policy)?
            .map(|(command, transition, _)| (command, transition)))
    }

    /// For a trusted, local recorder only. Moves the pilot's exact issued decision
    /// out of the already-built observation after acceptance. This is private to
    /// the actor and must never be sent to another seat or a spectator.
    pub fn submit_pilot_recorded(
        &mut self,
        seat: SeatId,
        policy: &mut policy::Policy,
    ) -> Result<Option<(Command, Transition, Decision)>, policy::PilotError> {
        use policy::PilotError;
        policy.clear_decision_trace();

        #[cfg(feature = "native-profile")]
        let _profile = profile::scope("game.pilot");
        let Some((pick, issued)) = self.propose_routed_pilot(seat, policy)? else {
            return Ok(None);
        };
        // The issued decision was prepared under this same exclusive borrow.
        let transition = self
            .submit_staged(&pick.command, Some(&issued))
            .map_err(PilotError::Authority)?;
        let command = policy.record(pick);
        Ok(Some((command, transition, issued)))
    }

    /// Trusted offline analysis only. Review a single different strategy using
    /// the incumbent seat's own memory, with no command, result or opponent
    /// hand as input. Never issue this private trace to another participant.
    /// The proposal has not been accepted and must not be counted as a move.
    pub fn preview_ranker(
        &self,
        seat: SeatId,
        incumbent: &policy::Policy,
        alternative: policy::PolicyVersion,
    ) -> Result<Option<(Command, Decision, policy::DecisionTrace)>, policy::PilotError> {
        use policy::{PilotError, PolicyStop};
        let mut candidate = incumbent
            .fork_for_comparison(alternative)
            .ok_or(PilotError::Policy(PolicyStop::UnsupportedDecision))?;
        candidate.enable_decision_trace();
        let Some((pick, issued)) = self.propose_routed_pilot(seat, &candidate)? else {
            return Ok(None);
        };
        let command = candidate.record(pick);
        let trace = candidate.take_decision_trace().ok_or_else(|| {
            PilotError::Observation(Error::new(
                ErrorCode::InvalidState,
                "comparison trace is missing",
            ))
        })?;
        Ok(Some((command, issued, trace)))
    }

    fn propose_routed_pilot(
        &self,
        seat: SeatId,
        policy: &policy::Policy,
    ) -> Result<Option<(policy::PolicyPick, Decision)>, policy::PilotError> {
        use policy::PilotError;
        if policy.seat() != seat {
            return Err(PilotError::Authority(Error::new(
                ErrorCode::ForeignPilot,
                "Policy seat differs from the routed seat",
            )));
        }
        if self.decision_owner() != Some(seat) {
            return Ok(None);
        }
        let decision =
            scheduler::decision(&self.catalog, &self.state).map_err(PilotError::Observation)?;
        if let Some(issued) = &decision {
            if issued.actor != seat || issued.revision != self.state.revision() {
                return Err(PilotError::Observation(Error::new(
                    ErrorCode::InvalidState,
                    "Decision actor or revision differs from pilot turn",
                )));
            }
            if let Some(pick) =
                policy.pass_if_forced(issued, scheduler::turn(&self.state).number, |offer| {
                    let wire::Action::Activate { source, ability } = &offer.action else {
                        return false;
                    };
                    let Ok(card) = self.state.object(*source) else {
                        return false;
                    };
                    if card.controller != seat
                        || card.zone != state::Zone::Battlefield
                        || card.phased_out
                        || card.face_down
                        || self.state.copied_token_form(*source).is_some()
                        || self.state.synthetic_token_form(*source).is_some()
                    {
                        return false;
                    }
                    self.catalog
                        .card(&card.definition)
                        .is_some_and(|definition| policy::pure_mana(definition, ability, offer))
                })
            {
                return Ok(Some((pick, decision.expect("checked above"))));
            }
        }
        let mut observation =
            view::observe(&self.catalog, &self.state, Viewer::Seat(seat), decision)
                .map_err(PilotError::Observation)?;
        if policy.needs_action_advice() {
            view::populate_policy_advice(&self.catalog, &self.state, &mut observation)
                .map_err(PilotError::Observation)?;
        }
        if policy.needs_tactical_advice() {
            view::populate_tactical_advice(&self.catalog, &self.state, &mut observation)
                .map_err(PilotError::Observation)?;
        }
        if policy.needs_pressure_advice() {
            view::populate_damage_estimates(&self.catalog, &self.state, &mut observation)
                .map_err(PilotError::Observation)?;
        }
        if policy.needs_commander_advice() {
            view::commander::populate(&self.state, &mut observation, policy.equip_commanders());
        }
        if policy.needs_resource_advice() {
            observation.high_mana_demand = view::initiative::mana_demand(&self.catalog, &observation);
        }
        if policy.needs_opening_plan() {
            observation.opening_plan = view::opening::estimate(&self.catalog, &self.state, &observation);
        }
        if policy.needs_color_advice() {
            observation.funding_lands = view::colors::development_lands(&self.catalog, &observation, policy.price_opening_colors());
            if policy.price_opening_colors() && observation.opening_plan.is_some() {
                observation.missing_opening_color = view::colors::missing_opening_color(&self.catalog,&observation);
            }
        }
        if policy.needs_initiative() {
            view::initiative::populate(
                &self.catalog,
                &self.state,
                &mut observation,
                policy.adaptive(),
            )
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
        let issued = observation.decision.take().ok_or_else(|| {
            PilotError::Observation(Error::new(
                ErrorCode::InvalidState,
                "Pilot command has no issued decision",
            ))
        })?;
        Ok(Some((pick, issued)))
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
