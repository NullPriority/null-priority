//! Pure predicate, amount, public-query and condition grammar.
//!
//! This owner translates captured operands into canonical card-program values.
//! It consumes the captured-input foundation without depending on compiler
//! orchestration, spell-cost compilation, instruction dispatch or game execution.
//! Spell-price authentication remains in `np-lowering`'s quantity adapters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod predicates;
pub mod quantities;
