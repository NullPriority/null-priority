//! Captured compiler inputs, source-scoped context and strict field diagnostics.
//!
//! This stable foundation shares the canonical program types with sibling grammar
//! owners. It has no instruction dispatch, compiler orchestration or game execution.

#![forbid(unsafe_code)]

pub mod context;
pub mod diagnostics;
pub mod input;
