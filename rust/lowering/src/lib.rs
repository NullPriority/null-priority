//! Null Priority V6 card-program lowering and projection crate (`np-lowering`).
//!
//! - **Owns**: Captured V6 `CardRecord` + `CardProgram` lowering, strict validation
//!   orchestration via `np-card-program`'s checked `artifacts::projection` façade,
//!   gap ranking, diff reporting, verified pack emission, and the `np_project` CLI.
//! - **Consumers**: `np_project` CLI and developer/CI corpus projection lanes.
//! - **Permitted dependencies**: `np-card-program`, `np-game-types`, and optional deps `ring`,
//!   `serde`, and `serde_json` behind `native-game` (no PyO3, server, or UI dependencies).
//! - **Conformance support**: Non-default `test-support` exposes pure shared fixtures and
//!   read-only projection probes. It must never introduce a runtime dependency.
//! - **Public entry points**: `np_lowering::lowering` (`native-game` feature) and
//!   `bin/np_project.rs` (`np_project`).
//! - **Invariants**: `#![forbid(unsafe_code)]`; fail closed on unknown fields, opcodes, or
//!   schemas; never expose synthetic catalogs as playable runtime state.
//! - **Exact focused tests**: `cargo test -p np-lowering --features native-game`.
//! - **Compatibility contracts**: Pure Rust 2024 edition targeting MSRV 1.101; CPython-free
//!   `np_project` binary built with `--no-default-features --features native-game --locked`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

#[cfg(feature = "native-game")]
pub mod lowering;
