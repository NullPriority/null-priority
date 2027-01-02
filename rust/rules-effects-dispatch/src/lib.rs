#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Instruction execution dispatch, target resolution validation, and effect helpers
//! extracted from `rules-runtime/src/game/effects.rs`.

#[cfg(feature = "native-game")]
pub mod compat;
#[cfg(feature = "native-game")]
pub mod dispatch;
#[cfg(feature = "native-game")]
pub mod exec;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod helpers;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub mod targets;
#[cfg(feature = "native-game")]
pub mod types;

#[cfg(all(test, feature = "native-game"))]
mod test_host;

#[cfg(feature = "native-game")]
pub use self::compat::{
    completed, effect_error, effect_mana_slot, invalid_state, madness_cast_slot, match_context,
    pending_effect,
};
#[cfg(feature = "native-game")]
pub use self::dispatch::resolve_next_instruction;
#[cfg(feature = "native-game")]
pub use self::host::EffectsDispatchHost;
#[cfg(feature = "native-game")]
pub use self::targets::{
    cause, public_group_destruction, resolution_target_count, uses_trigger_context,
    validate_resolution_targets,
};
#[cfg(feature = "native-game")]
pub use self::types::{EffectDecision, EffectProgress, InstructionOutcome};
#[cfg(feature = "native-game")]
pub use np_card_program::vocabulary::{complete_creature_subtype_sequence, CREATURE_SUBTYPES};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::{
    ApprovedOptional, ChooseDamageSourceRequest, EffectContinuation, InstructionFrame,
    PendingInstruction,
};
