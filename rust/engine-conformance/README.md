---
title: "Engine conformance"
status: "current"
authoritative_source: "rust/engine-conformance/Cargo.toml and tests/projected_pack.rs"
verified: "2027-01-01"
audience: "Rust engine contributors"
maintenance: "hand-maintained"
---

# Engine conformance

This package tests verified compiler output through the public rules runtime.
It owns scenarios that combine pack emission, game execution, restoration, and
replay. Pure compiler and program-schema tests stay with their owning crates.

Run `cargo test -p np-engine-conformance` for these composed scenarios.

The dependency on `np-lowering` enables its non-default `test-support` feature.
That surface contains one shared owner for pure fixture builders, read-only
projection forwarding, and metadata getters. It is absent from normal compiler
builds and must never acquire a runtime dependency or an unchecked playable
catalog constructor. Runtime authority enters these tests through the same
checked public pack-loading and game APIs used by applications.
