//! Immutable target declarations, recipient bindings and private-selection shapes.
//!
//! Cross-family operation construction stays in the card-program orchestrator.
//! This package owns no executable instruction, gameplay state or actor capability.

#![forbid(unsafe_code)]

pub mod action_targets;
pub mod allocated_damage;
pub mod attachment;
pub mod movement;
pub mod private_selection;
pub mod recipient;
pub mod source_identity;
pub mod validation;

pub use action_targets::{TargetGroup, TargetRequirement};
pub use movement::AnnouncedTargetMove;
pub use np_game_types::identity::{AbilityId, CardId};
pub use np_program_queries::{
    CardType, CombatStateFilter, ControllerRelation, CounterKind, Keyword, ManaColor,
    ObjectPredicate, object_predicate, quantity,
};
pub use recipient::RecipientRef;
