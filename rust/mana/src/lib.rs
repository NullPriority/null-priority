//! Deterministic mana payment search over caller-supplied offers.
//!
//! This crate owns the shared pool arithmetic, bounded source search, ordered
//! funding search, and scored auto-tap solver. It has no game state, Python,
//! serialization, or host dependencies. The caller remains responsible for
//! issuing legal offers and validating and committing a selected payment.
//!
//! The rules runtime reexports these modules to preserve existing Rust paths.
//! Run the isolated solver tests with `cargo test -p np-mana --locked`.

#![forbid(unsafe_code)]

pub mod mana_search;
pub mod mana_solver;
pub mod ordered_mana;
pub mod triggered_mana_variants;
