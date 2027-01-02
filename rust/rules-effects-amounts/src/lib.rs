#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Shared effect amount evaluation and non-mana optional payment handlers
//! extracted from `np-rules-effects-core`.

#[cfg(feature = "native-game")]
pub mod amounts;
#[cfg(feature = "native-game")]
pub mod compat;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub mod optional_payment;

#[cfg(feature = "native-game")]
pub use host::{
    BASIC_LAND_TYPES, CounterAmountUpdate, CounterDirection, CounterReceipt, CrimeRecord,
    DepartureDemand, EffectsAmountsHost, EventChanges, EventTimeInfo, ExtendedReduction,
    MatchContext, PaidCounterRemoval, PaymentQuote, PreparedCounters, QuoteDomainUpdate,
    QuotedSlotDomain, ReadStage, ResolvedCounterLeg, RevealedCreature, TargetContext,
};

#[cfg(feature = "native-game")]
use np_rules_state_data::effects::EffectContinuation;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::target_reveal::EffectResultReceipt;
#[cfg(feature = "native-game")]
use np_rules_state_data::events::EventId;
#[cfg(feature = "native-game")]
use np_rules_state_data::scheduler::StackEntry;
#[cfg(feature = "native-game")]
use np_rules_state_data::state::SeatId;
#[cfg(feature = "native-game")]
use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext};

#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

#[cfg(feature = "native-game")]
pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

#[cfg(feature = "native-game")]
pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

#[cfg(feature = "native-game")]
pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

#[cfg(feature = "native-game")]
pub fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

#[cfg(feature = "native-game")]
pub fn cause(entry: &StackEntry) -> Option<EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}
