---
title: "Null Priority native rules"
status: "current"
authoritative_source: "rust/rules-runtime/Cargo.toml and quorune/native_rules.py"
verified: "2026-12-04"
audience: "Rust and Python rules runtime contributors"
maintenance: "hand-maintained"
---

# Null Priority native rules

The Rust rules library can run without CPython. The default build exports
the `_quorune_rules_native` extension required by the Python rules entry
points. Its existing detached kernels leave authoritative mutations, events,
and persistence with their current callers. The `native-game` feature adds
the shared authoritative game core for the admitted native mechanic slice.

Closed small-cardinal words are shared through the private
`src/small_cardinal.rs` parser. Cast-Amass, impulse-access and paired-counter
grammars keep their own clause recognition, normalization and cardinality
constraints; the shared parser accepts only their existing `a` and `one` through
`ten` vocabulary. It adds no Python export or ABI.

```powershell
cargo test --locked --no-default-features --manifest-path rust/rules-runtime/Cargo.toml
$build = ./.venv/Scripts/python.exe -B rust/migration/build_native.py | ConvertFrom-Json
$env:PYTHONPATH = $build.module_directory
```

These commands use the worktree's private CPython 3.12 interpreter on Windows.
The builder records the exact Rust input checksums and stores each binary in
its own module directory. The loaded extension must match the ABI published by
each owner.

## Build the native game

The standalone runner consumes the core and prebuilt card artifacts.

```powershell
cargo build --release --locked --no-default-features --features native-game --bin np_native --manifest-path rust/rules-runtime/Cargo.toml
```

Use the [profile preparation helper](../../.agents/skills/native-migration/scripts/prepare_game_profiles.py)
to emit the approved catalog versions and stock replay fixtures from one pinned
database and verified stock extension. The helper seals the artifacts in a
`game-profiles.json` receipt. Its `test` command and the local
[PowerShell wrapper](../../.agents/skills/native-migration/scripts/run_paired.ps1)
use that same receipt for both strict native and record tests. See the
[native migration workflow](../../.agents/skills/native-migration/SKILL.md)
for the exact commands and explicit-input compatibility.

To build the opt-in Python adapter to the same core, select `--native-game`
with the same private interpreter. The builder records explicit `python` and
`native-game` features and binds them into its build receipt and cache key.
Use a single build receipt for that interpreter and native-game selection.

```powershell
$build = ./.venv/Scripts/python.exe -B rust/migration/build_native.py --offline --native-game | ConvertFrom-Json
$env:PYTHONPATH = $build.module_directory
```

The command builds the extension library only. Select the native backend
explicitly at match creation. Restore with the catalog identity pinned by the
checkpoint.

Historical Game Record compatibility uses the separate game-api manifest.
The opt-in reader verifies the record and maps its admitted state to the same
native snapshot contract. Select `--suite record` for that boundary alone or
`--suite both` to include the standalone suite.

To build the instrumented standalone runner, select `native-profile`. Keep
its measurements and build identity with the profile. Use the ordinary
`native-game` build for clean performance comparisons.

```powershell
cargo build --release --locked --no-default-features --features native-profile --bin np_native --manifest-path rust/rules-runtime/Cargo.toml
```

## Reuse a verified module on the same build host

For release builds, keep a single private module cache outside the
installation. Submit an independently reviewed `--profile-sha256` digest
covering the compiler and linker toolchain, Cargo configuration and
dependencies, SDK, Python ABI, flags, target, host and build environment.
Keep the original builder receipt and its independently recorded digest.
Use the same profile and output root for a later consumer.

```powershell
& $python -B rust/migration/build_native.py --offline --output $cache --profile-sha256 $profile
& $python -B rust/migration/build_native.py --offline --output $cache --profile-sha256 $profile --reuse $origin --receipt-sha256 $approved
```

Run the first command for a build and the second for eligible reuse.
The consumer checks the original receipt, pinned module bytes, current
source digests, Cargo, Rust and Python identities and environment.
It emits a separate consumer receipt without changing builder provenance.
A mismatch requires a fresh build. Never reuse an unprofiled build.
Keep the installed ABI import, path and checksum tests. Ship only the
reviewed extension with the application. Cargo targets and caches stay
on the build host. A same-head-only certification still needs its own build.
