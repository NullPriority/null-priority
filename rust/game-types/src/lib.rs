//! Shared game vocabulary for authored programs and the rules runtime.
//!
//! This crate owns stable identities, printed card and object values, turn
//! vocabulary, target addresses, and errors. It depends only on serde and has
//! no mutable game state, catalog admission, scheduler, or execution machinery.
//! Existing runtime paths reexport these exact types for compatibility.
//!
//! This foundation allows authored programs to stop depending on the execution
//! engine in a later extraction. It does not by itself remove that dependency.

#![forbid(unsafe_code)]

pub mod card;
pub mod counter;
pub mod error;
pub mod identity;
pub mod object;
pub mod target;
pub mod turn;
