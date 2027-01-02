//! Thin shim forwarding to `np_rules_events_core::replacement_order`.

pub use np_rules_events_core::replacement_order::{
    AcceptedReplacementChoices, Candidate, EventPathExt, ReplacementClass, ReplacementOffer,
    ReplacementResumeKind, ReplacementResumeTarget, TokenBatchEntry, TokenBatchOutcome,
    TokenCreatureChoice, TokenDescriptor, TokenReplacementRuleRef,
    apply_token_creation_replacements, apnap_ranks, creature_choice_token_spec, next_offer,
    next_offer_for_resume, order_affected_events, require_nonzero_event,
    validate_resume_candidates,
};
pub use np_rules_state_data::events::replacement_order::{
    Application, EventPath, IntrinsicRule, ReplacementChoice, RuleOccurrence, Selection,
};
