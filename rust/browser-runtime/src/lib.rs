//! WebAssembly browser rules runtime crate (`np-browser-rules`, cdylib).
//!
//! - **Owns**: Browser-side `wasm-bindgen` bindings for generated rules helpers, priority,
//!   reference selection, and optional `projection` checks.
//! - **Consumers**: `web/` frontend bundle built for `wasm32-unknown-unknown`.
//! - **Permitted dependencies**: `wasm-bindgen`, plus optional `js-sys` and `np-rules-native`
//!   behind the `projection` feature (no PyO3, server, or filesystem dependencies).
//! - **Public entry points**: `wasm-bindgen` exports from `generated`, `priority`,
//!   `reference_selection`, and `projection` (`projection` feature).
//! - **Invariants**: Pure deterministic client-side helpers; never authoritative over match
//!   outcome or hidden information.
//! - **Exact focused tests**: `cargo check -p np-browser-rules --target wasm32-unknown-unknown`
//!   (and with `--features projection`).
//! - **Compatibility contracts**: Rust 2024 edition targeting MSRV 1.101; `cdylib` targeting
//!   `wasm32-unknown-unknown` with `wasm-bindgen =0.2.130`.

mod generated;
mod priority;
mod reference_selection;

#[cfg(feature = "projection")]
mod projection;
