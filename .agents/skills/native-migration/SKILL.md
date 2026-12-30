---
name: native-migration
description: Audit, migrate and verify Null Priority gameplay through one shared Rust engine and its application adapter. Use for state, effect, binding, parity or native performance work and for reviewing residual changes.
---

# Native gameplay migration

Read the worktree instructions, [ownership decision](../../../docs/adr/0184-native-gameplay-authority.md),
[card workflow](../../../docs/extension/card-implementation.md) and
[verification policy](../../../docs/development/agent-workflow.md).
Use the active source, exact upstream contract and assigned paths. Keep a
single integration writer for shared schemas, Cargo inputs and test registration.

## Audit a slice

1. Trace a real card or decision from its compiler or setup through the live
   command, mutation, next decision and authorized projection. Mark indirect
   host calls, retained Python values and uncovered variants.
2. Freeze the registry and evidence references with
   `python .agents/skills/native-migration/scripts/baseline.py --revision <full-commit> --out <new-evidence-folder>`.
   Record database identity and compiler census separately. The baseline
   script records registry entries even when native evidence is absent.
3. Give the state transition to its existing owner. Record outstanding
   dependencies and affected clients before changing a shared contract.
   Use an explicit unsupported result for any unimplemented native branch.
4. Verify a positive case, a nearby rejection, state integrity after failure,
   and the relevant timing, visibility, interaction and replay cases. Group
   broad builds and checks after the related paths are integrated.
5. Check the selected native dependency tree, standalone run, ordinary
   application path and command-by-command equivalence. Record the exact
   revision and independent decision on retirement. Keep reports, captured
   states, profiles and build products outside tracked source.

## Exercise the shared core

The same preparation command generates versioned review packs and the
historical pass and cast-response fixtures for both native test programs.
Run in PowerShell with the pinned card database, the original stock
extension and a fresh ignored directory. Supply the SHA-256 from the
verified stock build receipt as `$stockDigest`.

```powershell
$py = ".venv/Scripts/python.exe"
$s = ".agents/skills/native-migration"
$out = "local/native-evidence/" + [Guid]::NewGuid().ToString("N")
New-Item -ItemType Directory -Path $out | Out-Null
$env:CARGO_TARGET_DIR = "$PWD/local/migration-target"
$manifest = "rust/rules-runtime/Cargo.toml"
$stock = & $py -B -c "from quorune.native_rules import native; print(native.__file__)"
if ($LASTEXITCODE) { throw "Stock extension unavailable" }
$head = git rev-parse HEAD
if ($LASTEXITCODE) { throw "Source identity unavailable" }
& $py -B "$s/scripts/prepare_game_profiles.py" prepare --repo . --source-commit $head --db $env:MTG_CARD_DB --stock-extension $stock --stock-extension-sha256 $stockDigest --output "$out/profiles" --review-schema 5 --review-roster "$s/assets/registered-roster.json" --starter-deck "The Powder Crew" --constructed-roster "$s/assets/constructed-city-roster.json" --snow-roster "$s/assets/snow-mana-controls.json"
if ($LASTEXITCODE) { throw "Profile preparation failed" }
& $py -B "$s/scripts/prepare_game_profiles.py" test --repo . --profiles "$out/profiles/game-profiles.json" --evidence "$out/paired" --cargo-target-dir $env:CARGO_TARGET_DIR --jobs 4 --offline
if ($LASTEXITCODE) { throw "Paired verification failed" }
```

Preserve every profile receipt, decision trace and binary digest.
`--offline` requires a primed Cargo cache. See the
[native build instructions](../../../rust/rules-runtime/README.md#build-the-native-game)
for selecting the ordinary, profiling and adapter builds. The
[card workflow](../../../docs/extension/card-implementation.md#verify-the-native-program-for-a-residual)
covers one-card inventory, production export and strict native diagnostics.
An artifact may load without a supported game setup for its profile.
Use a positive setup and the corresponding denial controls.

To recheck several already issued packs with one standalone binary, run
`scripts/verify_pack_set.py` in this skill. Supply `--binary <path>`,
`--binary-sha256 <build-digest>` and `--evidence <new-directory>`.
Repeat `--pack label=commander_review=<file>` with each actual review
profile and a distinct label. The receipt retains diagnostics even if
one or more packs are refused. A successful load verifies the artifact
and its shape. Use ordinary game commands to verify the behavior.

Run `scripts/verify-native-app.ps1` in this skill against the verified
adapter and review pack. Use its `Http` and `Browser` suites with the
same source and pinned database. The launcher validates the corresponding
hashes and records the isolated processes and cleanup.

## Benchmark and profile

Run the non-instrumented compilation at a quiet point. Reuse the variables
above. These complete workloads supplement the unchanged starter decks.
The first pair uses 37 lands per deck. The additional eight lists exercise
Equipment, combat, ramp, draw, token triggers, targeted interaction and burn.

```powershell
cargo build --release --locked --manifest-path $manifest --no-default-features --features native-game --bin np_native
$bin = "$env:CARGO_TARGET_DIR/release/np_native.exe"
& $py -B scripts/native_game_pack.py --db $env:MTG_CARD_DB --input "$s/assets/combat-roster.json" --pack-version 1 --output "$out/combat.json" --receipt "$out/combat-inputs.json"
$pair = @("--deck", "Cliff runners", "--deck", "Wing patrol")
& $bin play --artifact "$out/combat.json" --format duel @pair --seed 6173001 --first 0 --life 40 --policy bounded-aggro-v1.1 --games 12 --jobs 1 --max-decisions 8000 --max-ms 30000
& $bin play --artifact "$out/combat.json" --format pod @pair @pair --seed 6173002 --first 0 --life 40 --policy bounded-aggro-v1.1 --games 12 --jobs 1 --max-decisions 8000 --max-ms 30000
$pin = (Get-Content -Raw "$out/profiles/development-v2-receipt.json" | ConvertFrom-Json).fingerprint
& $py -B "$s/scripts/benchmark_native.py" --binary $bin --artifact "$out/profiles/development-v2.json" --expect-fingerprint $pin --suite controlled --output "$out/controlled.json"
```

`scripts/measure_native.py` in this skill records one invocation and
external timing. The controlled suite records warm-ups and failures as
well as measured games, with the same seeds for each seat rotation.
Use a separate `--target-dir` when building the instrumented profile.
Pass `--profile-out <path>` to that runner. Use this skill's
`scripts/profile_native.py --profile <path> --output-dir <new-directory>`
to inspect the twenty largest self and inclusive costs and the flamegraph.
Keep unprofiled comparisons separate and disclose any workload differences.
For a separate interaction-heavy run, export `assets/interaction-decks.json`
using `--pack-version 4`, then supply the exact fingerprint to the benchmark
helper with `--suite interaction`. Use `scripts/benchmark_counterbalanced.py`
for comparisons of two independently built binaries. Retain both orders,
original seed assignments, endpoints and all failed or capped runs.

## Measure the migration scope

`scripts/coverage_report.py starters --output <new-path>` builds the
entire published roster. Keep that unfiltered input for coverage. To exercise
an exact published deck in a game, pass `--deck "The Powder Crew"` or another
exact published name. Repeat `--deck` for a matchup. The selector preserves
original names, card quantities and commander designations. This
coverage roster sorts mainboard rows by name. Use a verified physical
registration when reproducing a game whose original slot order matters.
Use the unchanged full roster as the input to the repository's
`scripts/native_game_pack.py --inventory --pack-version 5 --db <db> --input <roster> --output <inventory>`.
Use `rust/migration/state_schema.py --repo . --output <state>` to build
the original field map from the baseline Git objects. For the second
storage report, add `--storage-contract m2 --source-receipt <packaged-source.json>
--verification-log <strict-suite.log> --suite-receipt <suite.json>` from
a matching frozen candidate. Pass the same three evidence files to the
coverage join. The digest and selector checks must agree with the recorded state rows.

Regenerate the comparison with this skill's `scripts/reconcile_native.py
--repo . --baseline <baseline.json> --candidate <full-commit> --output <reconciliation>`.
Join the outputs with `scripts/coverage_report.py report --census <pinned-coverage-directory>
--inventory <inventory> --roster <roster> --state <state> --reconciliation <reconciliation>
--output <new-path>`. Keep the baseline immutable. Use `scripts/capture_programs.py`
for a resumable private descriptor census. Retain every failure and partial
definition. Never check in raw card data or private checkpoints.

For a current accepted source use `scripts/seal_state_evidence.py` with
the compiled input map, source and suite receipts, both test logs,
original field inventory and reviewed per-field changes. Keep the live
storage and historical admission files together. `scripts/join_runtime_evidence.py`
checks their hashes and the requested case evidence against a shared
manifest. The coverage join accepts that same manifest in `--state`
with `--state-root <private-evidence-root> --state-sha256 <reviewed-digest>`.
It verifies both field sets against the baseline and reports v3 record
coverage separately from live runtime ownership.

Inspect saved transitions with `scripts/compare_historical_frames.py`.
Record the stock and native input hashes, exact command prefixes, available
choices and positive and negative outcomes. Use
`scripts/verify_standalone_run.py --validate-only` with a sealed local
plan and pinned capsule before launching the independent runtime proof.
A successful plan check does not run the binary. Keep the isolated run,
selected dependency graph and real application results as separate inputs.

Use the same frozen compiler program capture for each structural
comparison. Run `scripts/project_corpus.py` in this skill with the
specific raw producer files and matching source pin. The script validates
capture membership and every resumed block. Feed complete projection
directories into the ranking pass.

```powershell
& $py -B "$s/scripts/rank_native_gaps.py" --capture $capture --db $env:MTG_CARD_DB --projection $current --previous $previous --output "$out/gaps.json"
```

The report compares exact Oracle IDs and their individual ability keys.
A surviving ability on an incomplete card stays in scope. The comparison
writes its report before reporting a dropped card or ability as an error.
Shape totals overlap and count a card once per shape. It also reports
failures with no blocked ability row. Supply `--baseline <baseline.json>`
to the ranker for direct and transitive demand per registered capability.
Use the current projection once for this count, even when comparing two
versions. These counts help prioritize shared work. A dependency on a
rejected ability can be working correctly.

Use `assets/registered-roster.json` for the 43 registration and timing
cases. Keep the 34 neighbors in `assets/registered-controls.json` separate.
Track every refusal and keep the original starter lists unchanged.
`assets/constructed-city-roster.json` is a separate two-seat Constructed
test with private registrations under Commander Review. Use 20 life,
no commander and the original listed quantities.
`assets/snow-mana-controls.json` exercises production from distinct
sources on a land. It tests Snow provenance and ordinary mana payments.
Neither test changes the registration sample or authorizes another profile.
Resolve regressions against the original source before accepting the
cohort. For a first inventory omit `--previous`. Preserve incomplete
programs and unsupported clauses even when an exact sibling executes.

## Evidence

Separate offline generation, ongoing host execution, direct Rust execution
and adapter performance. A prepared input, a translated function or a policy
that avoids an unsupported action does not close an execution gap.
Count every started match. Record a blocked or truncated attempt with its
elapsed time, diagnostic and reproduction inputs. Compare like-for-like
games and fixed command sequences with the same legal alternatives.
