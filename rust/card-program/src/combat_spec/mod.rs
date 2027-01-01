//! Combat descriptor contracts, independent of declaration and damage execution.

pub use np_program_combat::declaration;
pub use np_program_combat::restrictions;
pub use np_program_combat::creature_damage;

pub use declaration::{BandQuality, ControllerCreatureStatRequirement, DeclarationRestriction, DefendingPlayerEvasion, basic_landwalk_type};
pub use restrictions::{AttackTaxScope, BlockerRestriction};
pub use creature_damage::{CreatureDamageMode, PowerDamageParticipant};
