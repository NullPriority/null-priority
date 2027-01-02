//! Canonical shared types used by [`EffectsBoardCallbacks`](crate::callbacks::EffectsBoardCallbacks).
//!
//! Where existing crates already expose identical definitions (`np-rules-effects-core`,
//! `np-rules-effects-zones`, `np-rules-effects-permanents`, `np-rules-layers`,
//! `np-rules-combat`), we re-export them directly instead of duplicating structs.

pub use np_rules_effects_core::host::{
    BoundAbilityBody, PaymentQuote, QuoteDomainUpdate, QuotedSlotDomain,
    ResolutionPaymentAnswer, TargetContext,
};
pub use np_rules_effects_zones::compat::{
    EffectDecision, EffectProgress, InstructionOutcome,
};
pub use np_rules_effects_zones::host::AdmittedInstruction;
pub use np_rules_layers::{
    ExtendedReduction, MatchContext, PermanentStatusChange, ReadStage,
};
pub use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext};
pub use np_rules_state_data::scheduler::StackEntry;

/// Pure error helper mirroring `effects::invalid_state`.
pub(crate) fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

/// Pure error helper mirroring `effects::effect_error`.
pub(crate) fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}
