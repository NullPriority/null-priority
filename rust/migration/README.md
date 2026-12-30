---
title: "Batch migration tools"
status: "current"
authoritative_source: "rust/migration/bulk_migration.py and rust/migration/migration_inventory.py"
verified: "2026-12-04"
audience: "contributors migrating rules and browser code to Rust"
maintenance: "hand-maintained"
---

# Batch migration tools

The migration tools read exact Git objects. They emit candidate Rust, source
provenance, supported and unsupported constructs, and differential tests.
The baseline inventory stays fixed at the chosen Git commit.

## One baseline sweep

Run `bulk_migration.py` once per baseline. It scans the pinned Python and
browser sources, generates functions, wire models, module and class
initializers, and browser candidates, and writes a source-region ledger for
every file in the baseline. The browser stage emits a separate Wasm crate for
candidates that take browser values and JSX factories from their host.
Supply the existing backend report, extension, and build receipt together to
reuse a compiled backend. Without those inputs, the driver generates the
backend and builds it when verification is requested.

Use `--backend-only` with `bulk_migration.py` and `migration_inventory.py` to
scope the denominator to the engine, compiler, server, persistence and Python
CLI. The sweep skips browser generation and checks in this mode. Use a
separate output directory per scope.

The portable stage links closed, typed sibling functions and single-definition
scalar constants from the same Python module. Its report records each direct
Rust call and the callee's source hash. Explicit bindings include the linked
source regions and whole-module hash. Verify those hashes and exercise the
normal entry point before counting a linked route as migrated behavior.

The object-function stage also links compatible positional calls to local and
first-party imported functions across generated Cargo shards. The private
table checks the current callable and its bound code before entering the Rust
body. Rebound callables and missing routes use the ordinary Python call.
Traced packs use that path to record each invocation.

Use `--check-generated` to type-check the standalone Rust and Wasm crates without
running the application. Add `--reuse-prepared` to check a previous generation-only
sweep using its recorded source digests. Use `--refresh-stage browser` with a
resumed sweep to regenerate only the browser candidates after a compiler change.
Use `--reuse-prepared --build-backend` to compile a generated backend and write its
binary receipt for later packaging and verification.

```powershell
$baseline = 'cd1c489ea1b7b6b032e15f246e6c5b7655e0c1ed'
py -3.12 -B rust/migration/bulk_migration.py --repo . --revision $baseline --output $sweep `
  --backend-report $backendReport --backend-library $nativeLibrary --backend-receipt $buildReceipt `
  --verify --reader-repo $baselineCheckout --reachability $reachabilityReceipt `
  --test test_loop_rule_closure --test test_priced_mana_sources `
  --test test_cast_source_placement --test test_counter_permissions
```

Use an isolated reader checkout at the pinned commit and the same Python
dependencies and test data as the control run. With `--verify`, each generated
crate gets a test or type check, and the application tests run with all selected
backend function candidates active together. A joint receipt from an earlier run can
be supplied with `--execution-receipt`. The driver checks its source revision,
library checksum, and candidate selection when a reachability receipt is
supplied. Use `--reuse-prepared` to resume with the checksum-verified crates
already in the output directory. When the joint tests pass but leave owners
unreached, supply prior focused results with `--focused-receipt PATH`, or
repeat `--retry-test TEST_NAME` to rerun only the remaining owners. Open
`sweep.json` for stage results, `source-regions.json` for each file's candidate
coverage, `repair-queue.json` for unsupported constructs ranked by remaining
baseline lines, and the stage logs for failures. The per-file ledger records
remaining lines inside rejected regions and lines outside the regions located
by a generator, including parts of class definitions and browser components.
Older reports can list a rejected function without a source range.
The reader audit also supports
`--reader`, `--test`, and selection offset and limit for debugging failures.
Candidate coverage records generated source. Application migration credit
requires verified application integration.

Generation-only function bodies include nested functions that receive Python
cells from a future adapter, and bodies whose decorator, type parameters,
or coroutine still need runtime binding. The pack builder leaves these bodies
out of normal application imports.

## Normal application imports

`pack_application_routes.py` verifies a built backend and stages routes for
the exact Python files used by an application checkout. Functions with
changed bodies stay on the Python implementation. Pass `--selection` to
repeat an earlier witnessed group, or omit it to stage all represented owners.
The original source files stay available for inspection and replay provenance.

```powershell
py -3.12 -B rust/migration/pack_application_routes.py --repo . --reader . --output $pack `
  --backend-report $backendReport --backend-library $nativeLibrary --backend-receipt $buildReceipt
py -3.12 -B rust/migration/verify_application_routes.py --reader . --manifest "$pack/manifest.json" `
  --output $verification --test test_loop_rule_closure --test test_priced_mana_sources
```

For a private application run, set `QUORUNE_RUST_MIGRATION_PACK` to the pack's
`manifest.json` before launching the existing server or CLI. Startup verifies
the native library and each adapted Python file against the pack. Launch
without that setting to use the Python implementations. Set a separate trace
path per process with `QUORUNE_RUST_MIGRATION_TRACE` when measuring native
reachability. Leave tracing disabled when benchmarking command latency.

`verify_application_routes.py` records the first execution of each Rust route
by default. Use `--trace-mode counts` when the total number of calls is needed.
Use `--batch-size` for independent test receipts. Use `--jobs` when the
batches can run concurrently against the same reader and fixtures. Pass the resulting
`batch-index.json` to `merge_application_coverage.py --batch-index` to merge
passing batches. The index retains failed batches for investigation.

Use `verify_card_program_pack.py` to compare the normal card-program compiler
with the Rust pack enabled and disabled. Pass the compact CI catalog produced
by `scripts/build_test_database.py build-ci`, plus `--offset` and `--count`
for an independent record cohort. The verifier checks canonical program and
error hashes for every record. Passing cohorts write receipts that the same
coverage merger accepts.

Pass the latest coverage receipt and the active pack to
`plan_application_route_tests.py` to rank existing tests by their direct
references to unexercised native owners. The planner estimates reachability.
Use the emitted `tests.json` with `verify_application_routes.py --test-file`
to collect actual reachability, then pass the resulting `receipt.json` to
`merge_application_coverage.py`. The merger checks the successful test exit,
trace, manifest and source baseline before counting additional lines.

`batch_object_functions.py --retry-unrepresented-from` builds a supplemental
crate from a previous scan's gaps. Build that crate on its own and pass its
build receipt to `pack_application_routes.py --supplement-receipt`. The pack
verifies each library, rejects duplicate exports, and uses the previously
built backend without recompiling it.

```powershell
$baseline = 'cd1c489ea1b7b6b032e15f246e6c5b7655e0c1ed'
py -3.12 -B rust/migration/migration_inventory.py --repo . --revision $baseline --output local/rust-baseline.json
py -3.12 -B rust/migration/batch_translate.py --repo . --revision $baseline --output local/rust-functions
py -3.12 -B rust/migration/batch_models.py --repo . --revision $baseline --output local/rust-models
cargo test --manifest-path local/rust-functions/Cargo.toml
cargo test --manifest-path local/rust-models/Cargo.toml
```

`batch_translate.py` lowers closed functions with supported types and
operations. Checked Rust arithmetic requests fallback when a result or an
intermediate leaves the represented range. Its candidate report records each
unrepresented top-level function and the first missing lowering. Explicit
`--select path:function` entries can generate Python bindings via
`--binding PATH`.

The compiler can lower bounded string and sequence iteration, checked scalar
updates, typed comprehensions, and append into a fresh local list with no
aliases. Generated string operations use Python code-point indexing and
whitespace rules. The normal compiler uses the generated reminder-stripping
and standalone-reminder operations. Their fallback handles values outside the
Rust string representation.

`batch_models.py` resolves declared fields, supported enums, and supported
inheritance. It also emits wire serializers from closed `to_dict` bodies
and runs comparable Python and Rust examples wherever the synthetic shape
is fully represented. Use `--binding PATH --auto-bind N --owner-prefix PATH`
to generate a batch of selected native adapters. Add `--adapter-patch PATH`
to generate the corresponding reviewable Python source patch. Check that
patch with `git apply --check` before applying it in a migration worktree.
The report records the exact selected models.

The application retains its current validation for generated wire models.
These tools generate source and parity evidence. Application migration
credit requires the generated implementation to run at the normal entry
point and pass the relevant saved-game and application checks.

`batch_decoders.py` can also generate closed field extraction for models
whose constructor invariants still run in Python. Pair `--direct-fields`
with `--allow-python-validation`. Verify a positive witness and malformed
shapes through each original `from_dict` method before applying its adapter.

The server uses native projection deltas for the snapshot trees it owns, and
the Python client uses native patch application when the document shape is
supported. To build and test the browser projection experiment, use
`python -B rust/migration/build_browser.py --projection` followed by
`node rust/migration/verify_browser.mjs . --projection`. The default browser
build uses the TypeScript reducer for projections.

`batch_object_functions.py` is a wider candidate generator for rules that
keep Python objects at the language boundary. It emits Rust control flow
against CPython's object protocols. Run it against pinned paths and use
`cargo check` on the emitted crate. Use `verify_object_functions.py` for the
selected differential and timing witnesses. For a large scan, use
`--shard-lines 18000` to divide compilation into separate Cargo dependencies.
The report records checksums for each generated Rust source. Use
`audit_object_readers.py --execute` to run selected generated functions
through ordinary application tests and confirm which owners are reached.
Use `--record-prefix quorune/` to discover reachable generated owners in a
passing Python control run. Pass its report to the generator with
`--select-from PATH` and to the native test run with `--selection-from PATH`.
Supply `--batch-size N` to execute each selected range in its own interpreter
and write a separate receipt.
The audit changes bindings only for its test run. Migration credit requires
an application entry point and behavior evidence.

The semantic runtime uses a generated Rust dispatcher for registered intent
classes. The source digest and ordered selectors are part of the native
module. Generate it with the following command, then format the emitted Rust
and build the rules extension. The existing Python dispatcher handles
unregistered classes and supplies the source for regeneration.

```powershell
py -3.12 -B rust/migration/batch_object_functions.py --repo . --revision $baseline --output local/rust-intent-dispatch --prefix quorune/semantic_runtime --select quorune/semantic_runtime/executor.py:_execute_single_intent --ordered-dispatch intent --runtime-module rust/rules-runtime/src/generated_intent_dispatch.rs
rustfmt --edition 2024 rust/rules-runtime/src/generated_intent_dispatch.rs
```

General transpilers and schema generators can support additional batches.
Py2many emits Rust for typed Python, while Typify generates Rust models from
JSON Schema. RustPython implements a Python interpreter, which can be useful
for compatibility during a migration. [Py2many](https://github.com/py2many/py2many) · [Typify](https://github.com/oxidecomputer/typify) · [RustPython](https://github.com/RustPython/RustPython)

## Standalone `np_native` acceptance (CPython-free)

Build `np_native` without CPython using `--no-default-features --features native-game`
(see `rust/rules-runtime/Cargo.toml`). The acceptance CLI subcommands are:

- `check-pack`: `--artifact PATH --review-profile commander_review|commander_duel|traditional`
- `admit-deck`: `--artifact PATH [--review-profile NAME] [--format commander|duel|pod|constructed|traditional] [--deck NAME ... | --registration ID ... | --decklist PATH ...]`
- `duel`: `--artifact PATH [--format duel|pod|constructed] [--deck NAME ... | --registration ID ...] [--label LABEL ...] [--seed N] [--first N] [--life N] [--review-profile NAME] [--policy NAME] [--policy-seed N] [--max-steps N] [--max-ms N] [--verify-save]`
- `replay`: `--artifact PATH --commands PATH [--format duel|pod|constructed --deck NAME ... | --registration ID ... | --resume PATH] [--verify-save] [--verify-visibility] [--roundtrip-every N] [--expected-hash SHA256] [--expected-events N] [--expected-revision N] [--max-ms N]`
- `inspect-save`: `--save PATH [--artifact PATH]`

Verify the compiled binary and selected Cargo feature graph without rebuilding
using `rust/migration/verify_native_game.py` (fails closed if any Python crate
or runtime fallback appears). When measuring latency, report `startup`, `policy`,
`recording`, and `execution` timings separately rather than folding them into a
single wall-clock total. Use `--features native-profile` (and `--profile-out`
in `play`) only for instrumented timing captures; leave tracing/profiling
disabled for baseline throughput checks.

## Differential vector workflow (5 invariants)

`export_test_vectors.py` exports JSONL differential test vectors consumed by
`_np_rules_native::game::diff_runner` via the integration harness in
`rust/rules-runtime/tests/game_differential_vectors.rs`:

- Built-in synthetic E2E vectors run in parallel by default under
  `--no-default-features --features native-game`.
- External exported JSONL vectors run through the `#[ignore]` test
  `external_jsonl_differential_vectors_from_env` with `NP_DIFF_VECTORS_PATH`
  pointing to the exported file.

Every vector checks five invariants:

1. **Legal delta** — accepted commands advance state hash and revision.
2. **Rejected/stale unchanged hash** — invalid, foreign, or stale commands leave
   the state hash unchanged.
3. **Privacy sentinels** — no private hand/library information leaks to other
   seats or spectators.
4. **Cold save/reopen hash** — snapshot JSON round-trip and `Game::restore`
   preserve the state hash.
5. **Deterministic replay** — replaying accepted commands reproduces the same
   hash and event stream.

## `HOLD-V6.md` status

Per `HOLD-V6.md`, `census/` and `np_project` work are paused/cancelled. Do not
resume or modify those tracks without explicit authorization.

## Portable CI/build recommendations

- Use `debug = "line-tables-only"` under `[profile.dev]` and `[profile.test]`
  to keep symbol size and link times down while preserving backtraces.
- Prefer portable `lld` / `rust-lld` as the linker on Windows MSVC targets.
- Keep separate cache keys for the `python` feature build and the CPython-free
  `native-game` build so feature graphs do not thrash each other.
- Pass `--no-fail-fast` to test runs so all failing targets report in one pass.
- Updates to `.github/workflows/generated-artifacts.yml` await explicit user
  approval before editing.
