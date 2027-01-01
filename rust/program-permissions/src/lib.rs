//! Immutable cast routes, prices and action-permission descriptors.
//!
//! These terms validate supplied immutable facts. Card assembly and live
//! eligibility remain in their respective orchestrators.

#![forbid(unsafe_code)]

pub mod cast_permissions;
pub mod permission_spec;

pub use np_game_types::card::{CardType, ManaColor, ManaCost};
pub use np_program_costs::{cost, selected_cost};
pub use np_program_queries::{Keyword, land_type_override, object_predicate, quantity};
