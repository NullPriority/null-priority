//! Core trigger lowering grammar owners extracted from `np-lowering`.
//!
//! Covers shared trigger helpers, predicates, intervening conditions, targeting/crime
//! triggers, tap/mana subscriptions, cycling, committed-token triggers, land-played
//! triggers, tapped-arrival triggers, cast-result triggers, graveyard Aura return
//! triggers, entry/zone/death triggers, and spell-cast triggers.
//!
//! Must not depend on `np-rules-native`, `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod cast_results;
pub mod committed_tokens;
pub mod common;
pub mod cycling;
pub mod entry_and_zone;
pub use np_lower_triggers_zone::graveyard_aura;
pub mod intervening;
pub mod land_played;
pub mod predicates;
pub mod spell_cast;
pub mod tap_mana;
pub use np_lower_triggers_zone::tapped_arrival;
pub mod targeting;

pub const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";
pub const COVERAGE_GRANTED: &str = "granted_triggered_ability";
pub const COVERAGE_BATCH: &str = "one_or_more_event_batch";
pub const COVERAGE_INTERVENING: &str = "intervening_condition";
pub const COVERAGE_MULTI_EVENT: &str = "fixed_multi_event_subscription";
pub const COVERAGE_ENTRANT_ABSENCE: &str = "fixed-entrant-name-absence";
pub const COVERAGE_PUBLIC_STATE_INTERVENING: &str = "fixed_public_state_intervening_condition";
