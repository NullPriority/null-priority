//! Cross-crate conformance tests for compiler output and authoritative execution.
//!
//! Execution scenarios live in this package so the compiler's normal, build,
//! and development dependency graphs remain independent of the runtime.

#![forbid(unsafe_code)]
