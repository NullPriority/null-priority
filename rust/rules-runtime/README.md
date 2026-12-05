---
title: "Null Priority native rules"
status: "current"
authoritative_source: "rust/rules-runtime/Cargo.toml and quorune/native_rules.py"
verified: "2026-12-04"
audience: "Rust and Python rules runtime contributors"
maintenance: "hand-maintained"
---

# Null Priority native rules

The Rust rules library can run without CPython. The default build also exports
the `_quorune_rules_native` extension required by the Python rules entry
points. Both entry points consume detached, validated state
and leave authoritative mutations, events, and persistence with their
existing owners.

```powershell
cargo test --locked --no-default-features --manifest-path rust/rules-runtime/Cargo.toml
$build = ./.venv/Scripts/python.exe -B rust/migration/build_native.py | ConvertFrom-Json
$env:PYTHONPATH = $build.module_directory
```

These commands use the worktree's private CPython 3.12 interpreter on Windows.
The builder records the exact Rust input checksums and stores each binary in
its own module directory. The loaded extension must match the ABI published by
each owner.
