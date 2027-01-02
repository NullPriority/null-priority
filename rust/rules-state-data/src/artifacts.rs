//! Extracted pure data types from `rules-runtime/src/game/artifacts.rs`.

pub mod cost;
pub mod static_payment;

pub use np_card_program::artifacts::*;
pub use np_game_catalog::artifacts::{
    Catalog, activation_requirements, cast_permissions, entry, validation,
};
