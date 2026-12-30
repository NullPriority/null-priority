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

Run at the repository root with the [local prerequisites](../../../docs/development/agent-workflow.md#local-environment)
and the exact pinned database. Start with a verified stock extension and
a new ignored evidence directory. The [native build instructions](../../../rust/rules-runtime/README.md#build-the-native-game)
cover the independent standalone, profiling and Python selections. Keep
their source and binary digests with the measurements.

```powershell
$py = ".venv/Scripts/python.exe"
$s = ".agents/skills/native-migration"
$out = "local/native-evidence/" + [Guid]::NewGuid().ToString("N")
New-Item -ItemType Directory -Path $out | Out-Null
$env:CARGO_TARGET_DIR = "$PWD/local/migration-target"
$manifest = "rust/rules-runtime/Cargo.toml"
$stock = & $py -B -c "from quorune.native_rules import native; print(native.__file__)"
$stockDigest = (Get-FileHash -Algorithm SHA256 -LiteralPath $stock).Hash
& $py -B scripts/native_game_pack.py --db $env:MTG_CARD_DB --input "$s/assets/interaction-roster.json" --pack-version 1 --output "$out/interactions.json" --receipt "$out/inputs.json"
& $py -B scripts/native_game_pack.py --db $env:MTG_CARD_DB --input "$s/assets/interaction-roster.json" --include-input "$s/assets/mechanic-roster.json" --pack-version 2 --output "$out/mechanics.json" --receipt "$out/mechanic-inputs.json"
& $py -B scripts/native_game_pack.py --db $env:MTG_CARD_DB --input "$s/assets/development-decks.json" --pack-version 2 --output "$out/development.json" --receipt "$out/development-inputs.json"
& $py -I -B "$s/scripts/legacy_fixture.py" --repo . --pack "$out/interactions.json" --db $env:MTG_CARD_DB --output "$out/legacy" --stock-extension $stock --stock-extension-sha256 $stockDigest
& "$s/scripts/run_paired.ps1" -Repository $PWD.Path -EvidenceDirectory "$out/paired" -V1Pack "$out/interactions.json" -V2Pack "$out/mechanics.json" -DevelopmentV2Pack "$out/development.json" -LegacyFixture "$out/legacy/reference-fixture.json" -CardDatabase $env:MTG_CARD_DB -CargoTargetDirectory $env:CARGO_TARGET_DIR
```

Stop on any unexpected nonzero exit. Keep generated records private.
Cross-check `$stockDigest` against the original build receipt before
using these results for acceptance. The two interaction decks are
deliberately land-heavy. They isolate an exchange or mandatory decision.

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
$pin = (Get-Content -Raw "$out/development-inputs.json" | ConvertFrom-Json).fingerprint
& $py -B "$s/scripts/benchmark_native.py" --binary $bin --artifact "$out/development.json" --expect-fingerprint $pin --suite controlled --output "$out/controlled.json"
```

`scripts/measure_native.py` in this skill records one invocation and
external timing. The controlled suite records warm-ups and failures as
well as measured games, with the same seeds for each seat rotation.
Use a separate `--target-dir` when building the instrumented profile.
Pass `--profile-out <path>` to that runner. Use this skill's
`scripts/profile_native.py --profile <path> --output-dir <new-directory>`
to inspect the twenty largest self and inclusive costs and the flamegraph.
Keep unprofiled comparisons separate and disclose any workload differences.

## Measure the migration scope

Use `scripts/coverage_report.py starters --output <new-path>` in this
skill to build the exact practice roster. Feed the result to the repository's
`scripts/native_game_pack.py --inventory --pack-version 2 --db <db> --input <roster> --output <inventory>`.
Use `rust/migration/state_schema.py --repo . --output <state>` to build
the original field map from the baseline Git objects. For the second
storage report, add `--storage-contract m2 --source-receipt <packaged-source.json>
--verification-log <strict-suite.log> --suite-receipt <suite.json>` from
a matching frozen candidate. Pass the same three evidence files to the
coverage join. The
digest and selector checks must agree with the recorded state rows.

Regenerate the comparison with this skill's `scripts/reconcile_native.py
--repo . --baseline <baseline.json> --candidate <full-commit> --output <reconciliation>`.
Join the outputs with `scripts/coverage_report.py report --census <pinned-coverage-directory>
--inventory <inventory> --roster <roster> --state <state> --reconciliation <reconciliation>
--output <new-path>`. Keep the baseline immutable. Use `scripts/capture_programs.py`
for a resumable private descriptor census. Retain every failure and partial
definition. Never check in raw card data or private checkpoints.

## Evidence

Separate offline generation, ongoing host execution, direct Rust execution
and adapter performance. A prepared input, a translated function or a policy
that avoids an unsupported action does not close an execution gap.
Count every started match. Record a blocked or truncated attempt with its
elapsed time, diagnostic and reproduction inputs. Compare like-for-like
games and fixed command sequences with the same legal alternatives.
