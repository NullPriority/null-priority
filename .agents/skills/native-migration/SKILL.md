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

Run from the worktree root under the [local prerequisites](../../../docs/development/agent-workflow.md#local-environment).
Use a new ignored output directory and the exact pinned database.
The [build instructions](../../../rust/rules-runtime/README.md#build-the-native-game)
describe the standalone and adapter selections. Keep the release runner
separate from the Python extension.

```powershell
$py = ".venv/Scripts/python.exe"
$s = ".agents/skills/native-migration"
$out = "local/native-evidence/" + [Guid]::NewGuid().ToString("N")
New-Item -ItemType Directory -Path "$out/receipts" | Out-Null
$env:CARGO_TARGET_DIR = "$PWD/local/migration-target"
$manifest = "rust/rules-runtime/Cargo.toml"
& $py -B scripts/native_game_pack.py --db $env:MTG_CARD_DB --input "$s/assets/interaction-roster.json" --output "$out/interactions.json" --receipt "$out/inputs.json"
$env:NP_NATIVE_CERT_PACK = "$PWD/$out/interactions.json"
$env:NP_NATIVE_GAME_PACK = $env:NP_NATIVE_CERT_PACK
$env:NP_NATIVE_CERT_RECEIPT_DIR = "$PWD/$out/receipts"
cargo test --locked --manifest-path $manifest --no-default-features --features native-game -- --include-ignored
cargo build --release --locked --manifest-path $manifest --no-default-features --features native-game --bin np_native
& $py -B scripts/native_game_pack.py --db $env:MTG_CARD_DB --input "$s/assets/combat-roster.json" --output "$out/combat.json" --receipt "$out/combat-inputs.json"
$bin = "$env:CARGO_TARGET_DIR/release/np_native.exe"
$pair = @("--deck", "Cliff runners", "--deck", "Wing patrol")
& $bin play --artifact "$out/combat.json" --format duel @pair --seed 6173001 --first 0 --life 40 --policy bounded-aggro-v1.1 --games 12 --jobs 1 --max-decisions 8000 --max-ms 30000
& $bin play --artifact "$out/combat.json" --format pod @pair @pair --seed 6173002 --first 0 --life 40 --policy bounded-aggro-v1.1 --games 12 --jobs 1 --max-decisions 8000 --max-ms 60000
```

Stop on any unexpected nonzero exit. Preserve the JSON on capped or
unsupported attempts. `scripts/measure_native.py` in this skill records
the runner, pack and external timing. The interaction decks are deliberately
land-heavy fixtures. The combat lists have 37 lands each and exercise a
wider combat workload. Neither covers the published starter suite.

## Measure the migration scope

Use `scripts/coverage_report.py starters --output <new-path>` in this
skill to build the exact practice roster. Feed the result to the repository's
`scripts/native_game_pack.py --inventory --db <db> --input <roster> --output <inventory>`.
Use `rust/migration/state_schema.py --repo . --output <state>` to build
the field map from the baseline Git objects.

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
