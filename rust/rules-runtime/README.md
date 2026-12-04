# Null Priority native rules

The Rust rules library can run without CPython. The default build also exports
the optional `_quorune_rules_native` extension used by the existing Python
rules entry points. Both entry points consume detached, validated state
and leave authoritative mutations, events, and persistence with their
existing owners.

```powershell
cargo test --locked --no-default-features --manifest-path rust/rules-runtime/Cargo.toml
$build = ./.venv/Scripts/python.exe -B rust/migration/build_native.py | ConvertFrom-Json
$env:PYTHONPATH = $build.module_directory
```

These commands use the worktree's private CPython 3.12 interpreter on Windows.
The builder records the exact Rust input checksums and stores each binary in
its own module directory. A Python run without the extension can continue
through the reference implementations. An installed extension must match
the ABI published by each owner.
