//! Combat descriptor contracts, independent of declaration and damage execution.

pub mod declaration;
pub mod restrictions;
pub mod creature_damage;

pub use declaration::{BandQuality, ControllerCreatureStatRequirement, DeclarationRestriction, DefendingPlayerEvasion, basic_landwalk_type};
pub use restrictions::{AttackTaxScope, BlockerRestriction};
pub use creature_damage::{CreatureDamageMode, PowerDamageParticipant};
