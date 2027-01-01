//! Closed target-domain, cardinality, allocation and grouped-role grammar.
//!
//! This owner validates captured target schemas into canonical program descriptors.
//! Source-specific instruction and price composition stays in `np-lowering`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod targets;
