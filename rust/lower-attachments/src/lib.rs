//! Aura/Equipment attachment and linked-exile lowering owners.
//!
//! Pure lowering crate extracted from `np-lowering`. Depends only on closed
//! compiler/grammar crates (`np-lowering-input`, `np-lower-queries`,
//! `np-lower-targets`, `np-lower-combat-rules`, `np-card-program`,
//! `np-game-types`). Token and trigger lowering hooks are supplied by the
//! caller via focused callback parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

#[allow(unused_imports)]
pub(crate) use np_card_program::OperationValidateExt;

pub mod attachments;
pub mod linked_exile;
