---
title: "Null Priority native rules"
status: "current"
authoritative_source: "Cargo.toml, rust/rules-runtime/Cargo.toml and rust/migration/build_native.py"
verified: "2027-01-01"
audience: "Rust and Python rules runtime contributors"
maintenance: "hand-maintained"
---

# Null Priority native rules

The Rust rules library is an `rlib` and runs without CPython. Its default
`native-game` feature includes the shared authoritative game core. Selecting
`--no-default-features` leaves the detached rule kernels. The separate
`np-python` package in `rust/python` builds the `_np_rules_native` Python
extension; it is an outward adapter to this library.

Closed small-cardinal words are shared through the private
[`small_cardinal.rs`](../python/src/small_cardinal.rs) parser. Cast-Amass, impulse-access and paired-counter
grammars keep their own clause recognition, normalization and cardinality
constraints; the shared parser accepts only their existing `a` and `one` through
`ten` vocabulary. It adds no Python export or ABI.

```powershell
cargo test --locked -p np-mana -p np-game-types -p np-card-program
cargo test --locked --no-default-features --manifest-path rust/rules-runtime/Cargo.toml
$build = ./.venv/Scripts/python.exe -B rust/migration/build_native.py | ConvertFrom-Json
$env:PYTHONPATH = $build.module_directory
```

These commands use the worktree's private CPython 3.12 interpreter on Windows.
The builder records the selected crate and its local dependency sources and
stores each verified binary in its own module directory. Cargo's mutable build
cache is separate from those immutable binary receipts. Its default cache lane
is stable within the worktree, toolchain and build selection; changing a source
invalidates the receipt without discarding all compiler artifacts. An explicit
`CARGO_TARGET_DIR` selects a caller-owned cache. The loaded extension must match
the ABI published by each owner.

The helper records the inputs associated with a completed cache lane. If
changed bytes have an older or preserved timestamp, it refreshes only the
owning local package before compiling. An existing lane without a matching
record receives one local-package refresh; registry dependencies remain cached.
The helper serializes its build/install transactions and records new inputs
only after a successful build with unchanged sources. Ordinary editor changes
continue to use Cargo's incremental freshness checks.

Mana search, payment solving and ordered mana production belong to `np-mana`.
The runtime reexports `mana_search`, `mana_solver`, `ordered_mana` and
`triggered_mana_variants`, preserving existing Rust caller paths. Run the
solver's package tests explicitly; testing the runtime does not run a
dependency's unit tests.

Shared identities, card/object/turn vocabulary, target addresses and pure
errors belong to `np-game-types`. Existing `game::state`, `game::artifacts`,
`game::scheduler`, `game::events` and `game::wire` paths reexport the same types.
The dependency is enabled by `native-game`; no-default kernel builds still
depend only on `np-mana`.

Immutable definitions, descriptor validation and supported-composition admission
belong to `np-card-program`. The runtime consumes its sealed `VerifiedPack`
through `game::artifacts::Catalog` and reexports existing descriptor paths.
Live-object queries, paid-cost receipts, state mutation and execution remain
here. The offline compiler depends directly on the program crate and shared
values. Tests that lower a captured input and then execute a game belong to
`np-engine-conformance`, keeping the compiler's test dependencies independent
of execution. See the [crate map](../../ARCHITECTURE.md#rust-ownership)
and [card owner map](../../docs/extension/card-implementation.md#rust-owner-map).

## Build the native game

The standalone runner consumes the core and prebuilt card artifacts.

```powershell
cargo build --release --locked --no-default-features --features native-game --bin np_native --manifest-path rust/native-cli/Cargo.toml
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
with the same private interpreter. The builder records the `native-game`
selection on `np-python` and binds it into its build receipt and cache key.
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
cargo build --release --locked --no-default-features --features native-profile --bin np_native --manifest-path rust/native-cli/Cargo.toml
```

## Measure builds and profile the runtime

Use the smallest package and target that answer the current question. All
profiles live in the root manifest. Development and test builds use incremental
compilation; the migration builder preserves those defaults for debug builds.
Release builds retain their normal optimization settings. Workspace-wide
commands also select Python, HTTP, SQLite and browser adapters and therefore
measure a different workload from a standalone engine build.

For repeated optimized builds, the opt-in `release-incremental` profile retains
release optimization, overflow checks, codegen units and LTO settings while
enabling incremental artifacts. Its first build populates a separate profile
directory; measure subsequent edits before choosing it for everyday iteration.
Keep ordinary release builds as the reference for performance comparisons.
Cargo's `-j` setting also governs coordinated compiler code-generation work:
`-j 1` is a memory-conscious selection, not full use of a multicore CPU. Compare
the same changed-source build with `-j 1` and `-j 2` before raising concurrency
further, and retain memory headroom for the application and other workers.

```powershell
cargo +1.101.0 build --profile release-incremental -p np-sim --bin np-sim --no-default-features --offline --locked -j 2 --timings
```

The executable is under `$env:CARGO_TARGET_DIR/release-incremental`, or under
the workspace's `target/release-incremental` when no target override is set.

```powershell
cargo check --locked -p np-rules-native --lib
cargo test --locked -p np-mana -p np-game-types -p np-rule-kernel
cargo test --locked -p np-card-program -p np-program-queries -p np-program-costs -p np-program-combat -p np-program-events -p np-program-targets -p np-program-permissions
$env:RUST_MIN_STACK = '16777216'
cargo test --locked -p np-ai -p np-native-cli
cargo test --locked -p np-lowering-input -p np-lower-queries -p np-lower-targets -p np-lower-costs
cargo test --locked -p np-lowering --lib
cargo test --locked -p np-engine-conformance
cargo run --locked -p xtask -- arch
cargo run --locked -p xtask -- inventory --root rust --output local/rust-inventory.json
```

The native CI test lane uses a 16 MiB Rust worker stack for large typed
fixture/snapshot tests. Use the same setting when a local libtest worker
exhausts its platform default stack. This setting changes the test process
environment; it is not a game rule or a larger heap limit.

The architecture check resolves the workspace with all features enabled and the
locked dependencies. It can populate missing optional dependency metadata.
For a fully primed offline cache, select
`cargo run --offline --locked -p xtask -- arch --offline`.
It rejects compiler-to-runtime and program-to-runtime edges across normal,
build and development dependencies. `cargo tree -p np-lowering -e normal,build,dev`
shows the compiler closure directly. A runtime implementation edit leaves its
program and compiler dependencies fresh; an authored descriptor change still
invalidates consumers. A clean simulator build continues to compile admission
and execution, so measure its result rather than deriving a promised speedup
from the number of packages.

The heuristic implementation lives in `np_ai::policy`. The runtime accepts its
proposals through `game::pilot::PilotPolicy` and retains decision issuance,
seat-scoped observation, payment validation and transactional submission.
`np_native` is built by `np-native-cli`, which composes the engine and policy;
there is no runtime-to-AI dependency. Ranker previews now use
`np_ai::policy::preview_ranker(&game, seat, &policy, version)`.

The 15,000-line source ceiling applies to authored production Rust. The
inventory also reports test, generated, example and complete physical lines,
so test compilation remains visible. The architecture report identifies
oversized existing crates as explicit debt and sets
`source_budget.all_crates_within_budget` to false while any remain. Small,
cohesive foundations do not need to grow to 5,000 lines.

Record a cold build in a fresh target directory, an unchanged rebuild in that
same directory, a rebuild after one representative source edit, and test
compilation separately. Do not clean the everyday cache to measure a cold
build. Keep the source revision/diff, toolchain, host, features, profile and job
count with each result. Cargo's timing report identifies compiler units and
the dependency path that limits concurrency.

```powershell
$env:CARGO_TARGET_DIR = Join-Path $PWD 'local/build-timing-target'
cargo build --locked -p np-rules-native --lib --timings
cargo build --locked -p np-rules-native --lib --timings
cargo test --locked -p np-rules-native --lib --no-run --timings
```

The first command is cold only when the chosen directory is fresh. Reports
appear in its `cargo-timings` directory. The existing `xtask bench-build`
wrapper also records elapsed time, exit status and logs for an exact command:

```powershell
cargo run --locked -p xtask -- bench-build --cmd cargo --label engine-dev --log-dir local/build-evidence --output local/build-evidence/engine-dev.json -- build --locked -p np-rules-native --lib --timings
```

Use the `profiling` Cargo profile for a sampling profiler. It inherits release
optimization and keeps debug information, writing a separate `target/profiling`
binary. It does not enable instrumentation by itself.

```powershell
cargo build --locked --profile profiling -p np-sim
cargo build --locked --profile profiling -p np-sim --features native-profile
```

The second selection enables the existing named runtime scopes. Keep its
build identity and timings separate from the uninstrumented binary. Compare
fixed packs, seeds, policies, seat rotations, accepted decisions and terminal
outcomes. Report pack/setup, simulation, observation/policy, recording/replay
and total process time separately. Crate boundaries identify owners; runtime
profiles determine which owner is actually expensive.

## Review a pilot and measure four-seat games

The opt-in `bounded-combat-v7` policy uses the native legal offers and payment
quotes. It screens the first full multiplayer opening hand for extreme land
counts, compares visible defenses and lethal lines, and considers blocks
against life and poison damage separately. Only a lone optional attacker can
hold back on a losing exchange estimate. It cannot see an opponent's hand,
future draws, exact Toxic amounts or cumulative commander damage in this view.
It assumes the standard poison threshold. Earlier policy IDs and the default
remain available as controls.

Build the [offline simulator](../sim/src/main.rs) on the same toolchain as the
engine. The examples use a reviewed V2 development pack and a private work
directory. Use the worktree's Python environment. The pack's entries must be
named `decks` with one commander and a main library. Do not flatten ordered
matches, partners, companions or sideboards to fit this interface.

```powershell
$env:CARGO_TARGET_DIR = Join-Path (Get-Location) 'target'
cargo build --release --offline --locked -p np-sim
$sim = Join-Path $env:CARGO_TARGET_DIR 'release/np-sim.exe'
$pod = @('Armory', 'Sky patrol', 'Cinder line', 'Wing guard')
$env:NP_SIM_TIMING = '1'
& $sim $pack 101 0 4000 bounded-combat-v7 @pod > $privateTrace
& .\.venv\Scripts\python.exe -B rust/sim/review/review.py $privateTrace --queue 12
& $sim bench $pack 101 5 4000 bounded-combat-v7 @pod > $benchLog
& .\.venv\Scripts\python.exe -B rust/sim/check_recording.py $sim $pack $benchLog
```

**Privacy.** JSONL, per-decision explanations and grading sheets contain
private information from multiple seats. Keep them outside source control
and the public match protocol. The trace writer uses only the acting seat's
view for each score. It does not give that view, future events, review grades
or the independent coach estimate to the bot. The opt-in diagnostic buffer
is excluded from policy checkpoints.

**Recording.** The game thread moves the original typed decision, accepted
command, ordered transition and policy explanation to a FIFO with space for
4,096 pending records. The separate recorder rebuilds the actor view from the
same starting setup before each replayed command. It verifies the issued
decision, command linkage, ordered transition bytes, final snapshot and
terminal status. It computes the independent evaluation and writes JSONL.
If the queue fills, play continues and certification fails at the first
missing index. No partial log qualifies. Wait for the final verified result
and a zero exit before grading. A budget stop can be replayed but does not
count as a finished game. With `NP_SIM_TIMING` set, stderr reports play time
through the last accepted command and elapsed time through verification and
flush. The latter includes thread startup and recorder catch-up. The process
stays alive until verification finishes. [check_recording.py](../sim/check_recording.py)
reruns the schedule with recording, checks the actor and command links and
compares winners and decision counts to the reference. It reports separate
play, verified and process times. It uses a private temporary trace per game.
Pass `--limit 16` for only the first complete seed block.

**Review.** Each trace distinguishes excluded offers, failed selection
attempts, the chosen offer and lower-ranked untried offers. Scores are local
to one decision. Equal scores use descending seeded tie keys, then original
order. Compare attack, block and target details only inside the same stage
and slot. A selected option without a scored detail is an observed choice,
not an exhaustive ranking. Numeric and conditional option spaces stay
symbolic. The independent `actor-coach-v1` uses signed priors and bounded
visible seat values, not a win probability. A positive difference in scores
is a request for inspection. Use [the reviewer](../sim/review/review.py)
with `--inspect INDEX`, `--export fresh.csv`, and `--grades edited.csv`.
Use one deterministic failing fixture and the intended corrected decision
for each repeatable mistake before tuning. Keep held-out seeds separate from
those used to tune. Do not use a weak teacher's ungraded choices as ground
truth for NullZero.

**Measurement.** The bench arguments are pack, starting seed, number of seeds,
decision limit, one policy or four comma-separated policies, then four deck
names. Every seed gets four cyclic seat rotations crossed with four starting
seats. Policies follow input deck slots. These rotations are correlated.
Timing includes game creation and the full native decision loop, including
all heuristic choices and command execution. It excludes pack loading, roster
assembly, replay, shadow evaluation and logging. Report median, p95, total
decisions per second, game length, failures and budget stops together.
Summaries price terminal games only. Check the total attempted count and
exit status before comparing. Status 1 includes faults and status 2 indicates
budget exhaustion without a fault.

Use [pairs.py](../sim/pairs.py) on two schedules that either replace a single
pilot or exchange V6 and V7 across the same two pairs of deck slots. Preserve
the exact pack, seeds, starting seats, budget and build. Compare each slot's
outcomes across the same opponents and retain incomplete pairs. Mixed pods
measure individual wins, not team play. A speed result or one winning seed
does not establish competitive strength.

**Roster gate.** [qualify.py](../sim/qualify.py) compares each unique ID with
a hash-pinned full projection, ruling out held IDs, wrong profiles, unresolved
findings, missing keys, differing instruction sequences and keyword drift.
Native pack decoding and `Game::create` enforce actual admission. For the
fixed pod, generate expectations independently of runtime results and run
the [real-card probes](../sim/tests/roster.rs). They start before casting or
playing the real card, perform targeted checks and compare restored resolution.
They do not cover every clause, interaction, alternate cost or possible game.

```powershell
$env:NP_SIM_ROSTER_PACK = $pack
$env:NP_SIM_ROSTER_CASES = Join-Path $env:CARGO_TARGET_DIR 'roster-cases.json'
& .\.venv\Scripts\python.exe -B rust/sim/roster_cases.py $pack $catalog $env:NP_SIM_ROSTER_CASES
cargo test --locked --offline -p np-sim --test roster -- --ignored --skip probe_all_registered_cards
$env:NP_SIM_BIN = $sim
& .\.venv\Scripts\python.exe -B -m unittest discover -s rust/sim
& .\.venv\Scripts\python.exe -B -m unittest discover -s rust/sim/review
```

**V8 trials.** Use `bounded-strategy-v8` to test joint attacks, defensive
reserves, damage targeting, combat tricks and keyword Equipment against
V7. The preset only ranks commands exposed to the acting player. It handles
simple targets with the same scoring code for the offer and its candidates.
Complex payments and mandatory combat continue through the bounded planners.
A visible kill estimate can be wrong when replacement effects or combat
restrictions change it. Validate with a real game. No preset change applies
to the default policy.

Use [aliases.py](../sim/review/aliases.py) to resolve a trace or benchmark
roster into stable adjective–noun names for display. Canonical input names
and replay identities remain unchanged. For private investigation set
`NP_SIM_REVIEW_POSITION=1` to include the acting player's observed board,
combat declarations, stack and hand. The recorder does this after the
engine has submitted the command by observing the separate replay game
**before** applying that command. Do not use these larger files to assess
normal logging speed. [capture_positions.py](../sim/capture_positions.py)
recovers both legs of a completed schedule and can reject any mismatch with
a previously recorded baseline. [losses.py](../sim/review/losses.py) builds
decision and seat tables. A game won by the other policy counts as one
loss even when two candidate seats participated. Score only the information
available to the acting seat and keep unknowns separate from errors.

**Candidate review.** The optional `bounded-pressure-v9` preset also
estimates simple visible color-matched damage additions, values exposed
flying threats and may hold one eligible flying or reach defender. Neither
the estimate nor the strategy changes damage rules or legal declarations.
Compare its results to V8 by matchup before selecting a pilot.

The experimental `bounded-initiative-v10` preset also considers whether
playing a mana source, repeatable payoff or damage amplifier first can make
a later play stronger. It separates an observed attack trigger from an
unblocked combat hit. The estimates are limited to supported typed forms,
including simple additive replacements. They must never modify combat
legality, stack resolution or the engine's damage amounts. Keep the
earlier pilots as reproducible controls.

The `bounded-tempo-v11` experiment only boosts mana development with a
positive immediate return. It checks for a matching card in the acting
player's visible hand, or a current eligible body for an attack trigger,
before promoting a repeatable payoff. It preserves the engine's pricing
and timing checks. The forecast assumes no hidden responses. Compare both
whole-game results and individual reversals, including what earlier strategies
did correctly in games they won.

The `bounded-defense-v12` candidate uses V8 offense and compares joint
blocks for ordinary attacks. Within the bounded search it prioritizes
preventing lethal damage, then the material exchange and life protected.
One or two blockers may be assigned to an attacker. A joint label describes
the assignment, while each logged edge retains its isolated score. Menace,
trample, infect, complex declaration slots, oversized boards and exhausted
search budgets return to the established policy. A combat estimate can miss a
replacement, damage split or trick. The scheduler still validates the move.

An optional fixture audit also exercises cards from decks still awaiting
qualification. Set NP_SIM_ALL_FIXTURE_CASES to a fresh file path and run
`python rust/sim/roster_cases.py PACK CATALOG OUT --all-fixtures` with
that path as OUT. Run the ignored roster tests without the skip filter.
For a newly emitted V6 fixture set NP_SIM_ROSTER_V6 as well. The V6 test
requires exactly equal deck registrations. Use the original V2 pack as
NP_SIM_ROSTER_PACK. Keep the V6 test skipped when only V2 is available.
These probes do not clear verification holds or establish equivalence
between the frozen V2 fixture and the current projection.

For ordinary Equip export, the pinned catalog activation and the printed
keyword slot must match the same face, line and fixed generic amount. Only
the printed slot carries the equip flag. Restricted and alternate costs
are outside this mapping. Run the ignored np-lowering test
`verify_native_equip_receipts_and_reject_crossed_slots` with
NP_SIM_EQUIP_CAPTURE set to the reviewed eight-deck capture JSONL.

After a pack qualifies, use `python rust/sim/pods.py SIM PACK OUT
--policy bounded-match-v19 --first-seed 412001 --seed-count 1
--decks D1 D2 D3 D4 D5 D6 D7 D8` to rotate eight distinct decks through
14 four-player pods. The first and last four lists form the first two
pods. Every pair of decks meets three times before rotating starting
players and seats. One seed gives 224 trials and 112 appearances per
deck. Reuse OUT with identical inputs to resume a run.

The experimental `bounded-adaptive-v13` pilot starts from V8 priorities
and the joint blocker search. A public damage amplifier in the actor's
command zone or on its battlefield activates the tempo priorities. The
forecast counts only active, visible replacements for the estimated
damage itself. For split damage, apply the addition separately to each
positive assignment and never to an unassigned blocker. A cast trigger
does not confer any information about cards an opponent may hold.

The opt-in `bounded-threat-v14` changes only multiplayer attack preferences
from V13. After reserving coordinated kills, it increases the score for
profitable lanes against opponents with substantial public combat pressure.
This approximation can reuse a blocker across multiple estimates. Keep
V13 as a control and measure both gains and losses per deck.

Use `python rust/sim/roles.py SIM PACK OUT --baseline bounded-strategy-v8
--candidates bounded-adaptive-v13 bounded-threat-v14 --first-seed 92001
--seed-count 12 --decks D1 D2 D3 D4` to change one pilot at a time. A common
control and all four input slots for each candidate play the same rotations.
The report counts the control once in the timing sample. Aggregate swings by
seed since the 16 rotations per seed are correlated. Reuse OUT to resume
an identical run. Use a new directory if any input changes. Exit 2 indicates
incomplete pairs and exit 3 flags a completed game at or over the time limit.

The opt-in `bounded-curve-v15` uses V13 after the opening. Only the acting
player's visible seven, revealed commander and configured rules enter the
curve estimate. In multiplayer it can use a free redraw for two or five
lands with no early development. In a duel it conserves cards, accounts
for the starting player's draw, and may keep a one-land hand with a
one-mana play on the draw. It pays for a second redraw only under extreme
conditions. Printed mana value is a rough signal and does not check color
availability. Unknown layouts fall back to the previous opening heuristic.
Run the paired format regression with NP_SIM_ROSTER_PACK set and
`cargo test -p np-sim --bin np-sim opening_decisions -- --ignored`.

The experiment `bounded-development-v16` changes only the first free
multiplayer redraw. It looks for cheap permanents, an affordable commander,
and creatures or token makers by turn three. It is more willing to redraw
a five-land hand. A mana-positive rock plus a follow-up can justify a keep.
The same hand in a duel, or under a paid mulligan, uses V15 unchanged.
Tests check identical actor hands, full command replay and separate cases
for low material, a thin curve and no early board.

The opt-in `bounded-resources-v17` starts from V15. If sacrificing a
permanent for a draw would consume an offered mana source, it can wait
through upkeep and draw, or retain that permanent while a visible spell
costs one to three more mana than the number of lands. Only the actor's
hand and revealed commander contribute to that estimate. It does not model
colored costs, commander tax, discounts or every alternate source.
Test its value separately from V16's opening experiment.

The `bounded-commanders-v18` pilot inherits V15 and considers commander
combat damage. On a declaration, use the remaining damage for the visible
attacker and that defender under the game's configured threshold and
identity rules. No private zones or registration lists enter this estimate.
An attack trigger cannot supply commander combat damage. Project immediate
commander kills only on open lanes. Prefer covering lethal commanders in
the bounded blocker search. Complex declarations such as banding still
fall back to the existing policy. Combat forecasts cannot anticipate hidden
responses, prevention or all replacement effects.

For the combined experiment select `bounded-match-v19`. It uses the V15
opening, V17 resource protection, and V18's commander finish and defense.
A nonlethal commander attack follows the ordinary life-total ordering.
The default and all historical pilot identifiers remain available.

The opt-in `bounded-colors-v20` extends V19 when a player can make more
than one land play choice. It prefers a land that immediately helps pay
for a visible permanent or a token spell. The estimate uses floating
mana, visible commander identity, and simple untapped sources whose mana
abilities the scheduler has actually offered. It abstains on ambiguous
tap abilities and unrecognized land outputs. It neither quotes payment
nor predicts responses or every cost modifier. Tests check the resulting
cast, payment and resolution, including a tapped versus untapped mana
creature and an opposing player's private hand.

The `bounded-curve-colors-v21` pilot may use the first free multiplayer
redraw when an otherwise affordable early permanent or token spell needs
missing colors and it sees no payable development. It preserves the V15
opening in duels and on paid redraws. If a functional hand requires a
manual override, the pilot supplies no justification and uses a selectable
offer. Test the difference with the same seven and with free redraws off.
For land plays it also recognizes one mana of any color and prefers a
strict superset of development options. Floating mana cannot be spent
twice. Restrictions, tapped lands and unrecognized output modes can make
the heuristic abstain. Pilot V21 and every comparison policy are opt-in.

Pilot `bounded-equipment-v22` uses V20's opening and land logic. It
prices visible commander combat damage before deciding whether to equip
a ready attacker. It considers the same defender's legal blocking prospects
and remaining commander threshold, without counting noncombat damage.
The open-board fixture compares a designated 18-power creature with the
same creature without the designation. It also tests blockers and pays
the real Equip cost before resolving the attack.

Use `python rust/sim/duels.py SIM PACK OUT --baseline bounded-adaptive-v13
--candidate bounded-curve-v15 --first-seed 171001 --seed-count 32
--decks D1 D2 D3 D4` for two-player tests on the same approved decks.
Every pairing gets both starting players, both seat orders and a policy
swap. The simulator verifies each replay. The report separates wins on
the play and on the draw, and groups the results by seed. The default
test uses 40 life and the engine's two-player rules. It does not establish
a rating in a separately regulated competitive duel format.

Use `python rust/sim/review/openings.py TRACE_FOLDER OUT.csv --assumed-lands
32 36 40` on detailed np-sim traces. It reports the probability of making
natural land drops through turn four using an assumed land count. It accounts
for a starting player's missed draw and how many free redraws remain. It
does not inspect the deck, future draws or opponent hands. The estimate
excludes color issues, draw spells, extra land drops and mana acceleration.
It cannot decide by itself whether to mulligan.

To isolate a slow benchmark game, take the **seated** policies and decks
from its individual row. Run `np-sim measure PACK SEED FIRST_SEAT BUDGET
POLICIES D1 D2 D3 D4`. For scope timings, build np-sim with
`--features native-profile` and replace `measure` with `profile`. Confirm
winner, turns and command count match before using timings. Instrumented
runs have overhead and belong outside the wall-clock sample.

Use `np-sim probe PACK TRACE CANDIDATE INDEX [INDEX ...]` on a completed
local v2 trace to try a different V7-or-later ranker for exactly one command
at a time. The baseline must reproduce its original commands, counts, and
result. Each probe independently restores the pre-decision snapshot and
copies each seat's own strategy memory. An altered command advances the
acting seat's memory before its original policy resumes. The challenger
cannot read the baseline command or later decisions. Seeded continuations
share a shuffle, not necessarily the same later draws. Outcomes are
conditional research evidence. Never use these results as features known
to the actor or add multiple recovered wins from one game.

For an exhaustive comparison use
`np-sim probe PACK TRACE CANDIDATE --against INCUMBENT`. Each eligible
decision gets an actor-only preview in the challenger’s local scale. If the
commands differ, replay the single change on a new game restored immediately
before the choice. The actual submitted alternative must match the preview.
An identical command keeps the baseline continuation. The simulation seat
and strategy memory never change during a preview. A null challenger score
for the original offer means exclusion, not zero points. Use
[reconsider.py](../sim/review/reconsider.py) with an audited command ledger
to retain separate challenger scores, tactical labels and outcome comparisons.

To compare targets without changing the offer, run
`np-sim targets PACK TRACE INDEX [INDEX ...]` on a completed v2 trace.
For spells, activations and triggered abilities, the probe supports one
exact target slot. Every other target in the actual
issued domain is tried in a separate restored position. The original command
and payments stay fixed apart from that target. The pilots resume with their
ordinary memory after the original offer. Keep blocked and failed branches
separate from completed games. With matching per-game output files,
[target_outcomes.py](../sim/review/target_outcomes.py) checks the authoritative
target indices against each original command and writes a private worksheet.

On an ordinary attacker declaration the same command emits a
`one_attacker` result with one entry per proposed change. One attacker may
hold back, join the attack, or change defenders. All other issued selections
retain their values and order. Only direct player lanes are supported.
A mandatory slot cannot be omitted. The complete declaration still goes
through the engine and rejected branches carry no credit. Read the
`changes` array using each branch's `candidate` index. Do not aggregate
these overlapping one-move continuations as independent wins.

[interventions.py](../sim/review/interventions.py) batches a CSV plan
with game, index, actor and category columns. The [scorecard builder](../sim/review/scorecard.py)
takes a loss decision ledger, single-move comparison CSV and a fresh private
HTML output path. It exposes only the actions in the audited cohorts,
not the private positions themselves. [compare_choices.py](../sim/review/compare_choices.py)
joins a reconsideration run to matching position captures for visible card
names and exact target assignments. Pass the enriched CSV to the scorecard
builder and specify the correct `--challenger` label. Numeric local assessments are
separate from policy scores and outcomes. An unscored choice stays open.

[challenge.py](../sim/challenge.py) runs two release schedules, checks
pack and executable identity, and saves a matched report. Supply
`--first-seed` and `--seed-count` by name. With `--focus 2`, only the
third input deck changes pilot. Other seats retain their original pilots.
Exit status 2 signals an incomplete pair and 3 signals a missed time
threshold in an otherwise complete schedule. Preserve those results.

**Strength evaluation.** Keep strategic choices independent of deck names.
Measure mana and curve failures for equipment and aggressive lists, tempo
and response opportunities for spells, permanent survival for creature
boards, and multiplayer threat assessment across all of them. Expand with
ramp, control, token, recursion, sacrifice and combo pods only after the
same roster gate, dedicated payoff tests and completed game trials. Separate
a bad pilot decision from an engine fault or an unrepresented rule. Profile
the common priority and pass path before adding bounded searches over
alternative lines. Any search must use only information the actor can know,
respect payment and continuation authority, and charge its time to gameplay.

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
