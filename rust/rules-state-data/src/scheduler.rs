//! Extracted pure data types from `rules-runtime/src/game/scheduler.rs`.

pub mod child_cast;
pub mod copied_choices;
pub mod departed_turns;
pub mod entry;
pub mod mana_retention;
pub mod miracle;
pub mod opening;
pub mod phase_insertion;
pub mod policies;
pub mod rule_modes;
pub mod runestone;
pub mod siege;
pub mod top_library_cast;
pub mod turn_agenda;
pub mod types;
pub mod yield_lifetime;

pub use self::departed_turns::TurnDeparture;
pub use self::phase_insertion::{ExtraCombatScheduleKind, PhaseBoundary};
pub use self::policies::{
    PriorityBoundary, PriorityEdit, PriorityEditReceipt, PriorityHoldView, PriorityStatus,
    PriorityWindowOutcome};
pub use self::rule_modes::{IdenticalTriggerOrder, MulliganBottomTiming, SchedulerRuleModes};
pub use self::turn_agenda::{
    BoundarySkipEntry, BoundarySkipQueue, DelayedCleanupKind, ScheduledEndCleanupQueue,
    SkippableBoundary, TurnEntry, TurnEntryId, TurnGrantSource};
pub use self::types::{
    DecisionRole, Direction, LibraryPileReply, ProgramRef, PublicStackAnnouncement,
    SchedulerEvent, SchedulerState, StackConclusion, StackDisclosureBasis, StackEntry, StackKind,
    StackObject, Step, TurnState};
pub use self::yield_lifetime::PriorityOpportunityFacts;

use std::fmt::Display;
use super::actions;
use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{SeatId, State};
use super::wire::{
    Command, Decision, DecisionId, Error, ErrorCode, Offer, OfferId, PaymentQuoteRequest,
    Transition};

/// The authenticated reply consumed by the current Game transaction.
#[derive(Clone, Debug, serde::Deserialize, Eq, PartialEq, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct NativeDecisionReceipt {
    pub actor: SeatId,
    pub revision: u64,
    pub decision: DecisionId,
    pub approved_optional: bool,
    pub event: Option<events::EventId>,
    #[serde(skip)]
    pub private_objects: Vec<super::state::ObjectRef>,
    #[serde(skip)]
    pub submitted_child_reply: Option<super::wire::Selection>,
    #[serde(skip)]
    pub submitted_child_action: Option<super::wire::Action>}
