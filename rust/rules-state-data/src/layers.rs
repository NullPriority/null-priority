//! Extracted pure data types from `rules-runtime/src/game/layers.rs`.

pub mod continuity;
pub mod facts;
pub mod forms;
pub mod modifiers;
pub mod phasing;
pub mod soulbond;
pub mod state_marks;

pub use self::continuity::{SourceContinuityHistory, SourceContinuitySnapshot};
pub use self::facts::CharacteristicFacts;
pub use self::forms::CopyValues;
pub use self::modifiers::TimedModifier;
pub use self::phasing::{LayersRuleModes, PhaseReturn, PhasingLifecycle, PhasingRecord};
pub use self::soulbond::{SoulbondMember, SoulbondPair};
pub use self::state_marks::PermanentStatuses;
