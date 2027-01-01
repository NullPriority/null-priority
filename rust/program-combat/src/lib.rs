//! Immutable damage, prevention, protection and combat declaration descriptors.
//!
//! Structural validation and immutable-fact matching live here. Declaration,
//! damage application, event publication and game state stay in the runtime.

#![forbid(unsafe_code)]

pub mod creature_damage;
pub mod damage_rules;
pub mod declaration;
pub mod prevention_scope;
pub mod protection;
pub mod restrictions;
pub mod target_prohibition;

pub use creature_damage::{CreatureDamageMode, PowerDamageParticipant};
pub use declaration::{
    BandQuality, ControllerCreatureStatRequirement, DeclarationRestriction, DefendingPlayerEvasion,
    basic_landwalk_type,
};
pub use np_program_queries::{
    CardType, ControllerRelation, CounterKind, Keyword, ManaColor, ObjectPredicate,
    ObjectStatePredicate, PowerBound, object_predicate, quantity,
};
pub use restrictions::{AttackTaxScope, BlockerRestriction};
