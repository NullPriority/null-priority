//! Actor policy integration over issued decisions and seat-scoped observations.
//!
//! A policy proposes a command and updates its own memory after acceptance.
//! It cannot mutate game state or issue capabilities. The game retains the
//! exclusive-borrow issuance check, authoritative payment quotes and the
//! existing transactional submission path for every proposal.

use std::fmt;

use np_card_program::artifacts::CardDefinition;
use np_rules_actions_payment::PaymentQuote;
use np_rules_state_data::state::SeatId;
use np_rules_state_data::wire::{Command, Decision, Error, Offer, PaymentQuoteRequest};
use np_rules_view::Observation;

#[derive(Debug, Eq, PartialEq)]
pub enum PolicyStop {
    WrongViewer,
    WorkLimit,
    UnsupportedDecision,
    UnsupportedGrant(Vec<String>),
}

impl fmt::Display for PolicyStop {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::WrongViewer => "policy requires the routed pilot's own observation",
            Self::WorkLimit => "policy work limit exceeded by this decision",
            Self::UnsupportedDecision => "policy could not fill an offered decision",
            Self::UnsupportedGrant(slots) => {
                return write!(
                    formatter,
                    "policy could not fill issued slots {}",
                    slots.join(", ")
                );
            }
        })
    }
}

#[derive(Debug, Eq, PartialEq)]
pub enum PilotError {
    Authority(Error),
    Observation(Error),
    Policy(PolicyStop),
}

impl fmt::Display for PilotError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Authority(error) | Self::Observation(error) => error.fmt(formatter),
            Self::Policy(error) => error.fmt(formatter),
        }
    }
}

impl std::error::Error for PilotError {}

impl From<PolicyStop> for PilotError {
    fn from(error: PolicyStop) -> Self {
        Self::Policy(error)
    }
}

/// Optional advice derived only from the routed actor's visible information.
/// These flags select projections; they never change legal offers or rules.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct PilotAdvice {
    pub action: bool,
    pub tactical: bool,
    pub pressure: bool,
    pub commander: bool,
    pub equip_commanders: bool,
    pub resource: bool,
    pub opening: bool,
    pub color: bool,
    pub price_opening_colors: bool,
    pub initiative: bool,
    pub adaptive: bool,
    pub continuation: bool,
    pub extended_continuations: bool,
}

/// A deterministic proposal/acceptance boundary, independent of any concrete AI.
/// Associated proposal data stays with its policy until the game accepts it.
pub trait PilotPolicy {
    type Proposal;
    type MemoryUpdate;

    fn seat(&self) -> SeatId;
    fn advice(&self) -> PilotAdvice;
    fn clear_decision_trace(&mut self);

    /// This ranking predicate never suppresses a legal action or priority stop.
    fn ignores_mana_offer(&self, definition: &CardDefinition, ability: &str, offer: &Offer)
    -> bool;

    fn pass_if_forced(
        &self,
        decision: &Decision,
        turn: u64,
        plain_mana: impl Fn(&Offer) -> bool,
    ) -> Option<Self::Proposal>;

    fn propose(
        &self,
        observation: &Observation,
        quote: impl FnMut(&PaymentQuoteRequest) -> Result<PaymentQuote, Error>,
    ) -> Result<Option<Self::Proposal>, PilotError>;

    fn into_command(proposal: Self::Proposal) -> (Command, Self::MemoryUpdate);
    fn record(&mut self, update: Self::MemoryUpdate);
}
