//! Strict captured price grammar shared by compiler owners.
//!
//! This crate owns immutable price parsing and cost-operand lowering. It never
//! calls whole-card compilation, permission dispatch, or live game execution.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod costs;
