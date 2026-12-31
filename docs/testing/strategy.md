---
title: "Testing strategy"
status: "current"
authoritative_source: "tests, quick gate, sharded PR certification, and nightly assurance"
verified: "2026-12-29"
audience: "all contributors"
maintenance: "hand-maintained"
---

# Testing strategy

Tests prove bounded behavior; generated inventories do not prove rules
correctness. Each change starts with focused tests and expands validation in
proportion to risk.

## Evidence layers

1. Unit tests cover typed values, parsers, legality predicates, and isolated
   rules helpers.
2. Transaction tests cover legal and illegal commands, rollback, costs,
   choices, state-based actions, and event ordering.
3. Replay tests prove canonical commands reconstruct the same authoritative
   state under pinned fingerprints.
4. Projection/privacy tests prove each principal sees exactly its allowed view.
5. Interaction tests cover capability pairs and high-risk multi-effect cases.
6. Browser tests prove the untrusted UI invokes the same server-issued actions
   across isolated contexts, reconnect, and persistence.
7. Generated CR/Oracle coverage records source linkage, review state, and
   residuals; it is not executable evidence by itself.

Artwork tests use pinned card facts and fixture images or a recording
renderer. Managed browser and Python test runs disable inherited image
generation settings. Live-provider artwork proofs run separately from the
test suite.

Capability evidence is an explicit generated relationship, not an inferred
test-name match. A migrated semantic family supplies positive and negative
behavior, malformed-input rollback, exact replay, and implementation-mutation
evidence. The tap-state family additionally characterizes CR 122.1d stun
replacement, effective creature types, phased-out objects, and no-op event
suppression while retaining honest blockers for the broader systems.

Compiler expectations identify one of three purposes:

- isolated leaf-parser acceptance or rejection;
- whole-card rejection caused by a specifically named unsupported sibling; or
- real-Oracle integration under the current supported semantics.

When integration makes a real card supported, convert its expectation to a
positive witness. Preserve a remaining exclusion with a deliberately
constructed boundary fixture or another independently justified case. Do not
derive expected support from the compiler under test or repeatedly substitute
an unrelated real card without naming the blocker being protected.

### Evidence for a playable card

A compiler fix can remove a blocker while a card is still missing its legal
action. Record that progress separately. To review a claim that a card plays
correctly, follow one Oracle ID through the following checks.

1. Map each rules clause, face and alternate cost to a test and an expected
   outcome derived from the card and the rules. Verify admission with the
   ordinary capability registry and the same catalog the game uses.
2. Start before the event that matters. Cast the card, activate the offered
   ability or declare the attack through the session. Check payment and
   timing, the priority window, the choices offered and the resolved result.
   A test that inserts an ability on the stack covers only the steps after
   insertion. Keep synthetic fixtures and patched handlers for smaller unit
   tests and deliberate failure injection.
3. Exercise a plausible mistake. For example, change the acting seat,
   remove a target in response or underpay. Check the expected rejection
   or resolution and verify that a rejected command changes no state.
   Include an interaction that could change the outcome. Check hidden
   information from another seat and replay through the important decision.
4. Run the named cases on both the compact and pinned catalogs. Use
   `resolve_pinned_card_db()` from `tests/common.py` and include required
   catalog rows in the shared fixtures. A missing required row must fail the
   witness. Record the tested revision, database identity, selectors,
   results and skips together. Recheck affected cases after integration.

Review the link between the claimed effect and its assertion. A passing
test of a different card, a skipped case or a successful preflight alone
leaves that effect unverified. The [rules assurance model](../rules/assurance-model.md)
describes the wider interaction and evidence requirements.

### Fixture ownership

A test-created `SemanticProgram` that borrows a runtime card's Oracle identity
must declare its own explicit `ability_id`. Test-shard validation enforces this
boundary so a later compiler promotion cannot make the synthetic program
collide with that card's newly trusted ability.

Rules fixtures that repeatedly register cards may load one verified capability
registry in class setup and reuse it for those registrations while fixture
inputs remain unchanged. Each test still creates its own engine, semantics and
state, and each original card still compiles and binds independently. Tests of
edited capability or evidence inputs use fresh invocations rather than that
fixture snapshot. Production trust checks retain their existing validation
scope.

Repeated gameplay tests with fixed decks may pass a class-owned
`prepared_rules_by_players` dictionary to `make_session`. Create it in
`setUpClass` and clear it in `tearDownClass`. The normal session constructor
checks the database, deck, profile, capability, evidence and pack identities
before copying the prepared rules into a fresh registry. Keep tests that
change those inputs or exercise deck compilation on the unprepared path.
When measuring this optimization, include the first preparation for every
seat count and compare identical initial identifiers, state hashes and
command histories.

An admission table that only registers cards and checks program binding may
reuse one fixture game across its rows. Give each card a distinct object
reference and retain every original's independent compilation, normal
registration and runtime-binding assertions. Gameplay witnesses keep their
own games, command sequences, consequences and replay checks.

The bound-effect fixture can opt into `register_fixture_cards_on_add` when
profiling shows that bulk registration dominates setup. Session creation still
registers every deck record. Each extra card is then registered through the
same generated compiler before the fixture adds it, once per semantic registry.
The test instance tracks only completed registrations, keyed by full card and
ruling content, capability/evidence fingerprints and current program content.
A new session or loaded registry is a separate scope. Existing reviewed programs
do not replace that registration. All action, privacy, save/load and replay
assertions remain.

A normal gameplay fixture contains exactly the printed abilities its witness
expects to execute. When a dispatcher test selects one or two related clauses,
use a correspondingly narrow synthetic source and select its already registered
current programs. Do not replace normal registered views with manually put
copies to select a subset. Repeated registration is idempotent; preserve the
existing views and verify their binding and accepted actions rather than
requiring another positive generation count.
Use a vanilla synthetic body for incidental attackers unless their own printed
triggers are part of the witness; normally registered abilities also affect
trigger-order choices before watchers reach the stack.

Fixtures that seed original replacement controls outside the deck setup use
`tests.common.register_current_fixture_programs` to register their current
source through normal compiler admission. A reviewed compatibility view does
not replace this registration or establish strict whole-card support. Keep
quantity, provenance, rollback and replay assertions active after a promotion;
preserve the distinction between current capability closure and a remaining
reviewed compatibility path.

### Local AI evaluation

Use a pinned local database. Run focused tests and bounded trials from the
repository root after setting `MTG_CARD_DB`. The same CPU pilot plays all
lists. The preset and held-out manifests supply inputs only to the demo
and trials. Custom rooms retain their ordinary admission path.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_local_ai.py tests/test_local_ai_decks.py tests/test_local_ai_eval.py tests/test_local_ai_server.py
.\.venv\Scripts\python.exe -m scripts.local_ai_eval --games 12 --seats 4 --seed 29001 --timeout 1800
.\.venv\Scripts\python.exe -m scripts.local_ai_eval --games 3 --seats 2 --seed 29301 --policies enhanced cheap random --timeout 900
.\.venv\Scripts\python.exe -m scripts.local_ai_eval --games 1 --seats 2 --start-index 4 --seed 29401 --policies enhanced-vs-cheap cheap-vs-enhanced --timeout 900
```

To compare the six demo decks, keep both pilots the same. This runs
each pair twice with the same seed and swaps which deck goes first.
Use distinct names to separate win totals for different lists.

```powershell
.\.venv\Scripts\python.exe -m scripts.local_ai_eval --manifest web/src/localAiDecks.json --policies navigator --seats 2 --round-robin --seed 59101 --timeout 900
```

Count both games in a pair, including any failures. Ten games per deck
can reveal a one-sided matchup but do not establish deck balance. Check
a different seed range before changing a list.

Use `--start-index` to replay the original rotation. Each trial starts an
isolated worker, blocks network and provider calls, checks the lists, and
submits responses through the browser's command validator. Reports under
`local/ai-evaluation` separate setup, decision, submission and engine costs.
A deadline, cap, stall or unavailable rules support is never scored as a draw.
The random comparison samples complete offers using the same field solvers.
The cheap comparison removes tactical scoring but retains the decision
contract. Rotating matched games compare behavior and reliability. They
cannot establish relative strength from a small self-play sample.

### Calibrate difficulty

Keep four measures separate. Deck preflight checks the engine. Rejected
commands, retries and terminal games measure reliability. A tactical test
asks whether the pilot chooses a defined outcome in a specific position.
Matched games measure relative strength under a particular deal and roster.
Check CPU decision time separately from projection, rules execution and
durable server latency.

```powershell
.\.venv\Scripts\python.exe -m scripts.local_ai_rubric --split development --output local/rubric-dev.json
.\.venv\Scripts\python.exe -m scripts.local_ai_rubric --split held-out --output local/rubric-holdout.json
.\.venv\Scripts\python.exe -m scripts.local_ai_ladder --blocks 3 --seed 29601 --workers 1
.\.venv\Scripts\python.exe -m scripts.local_ai_ladder --levels learner strategist --blocks 3 --seed 29701
```

For a separate challenge set, run
`python -m scripts.local_ai_challenge --output local/challenge.json`
with the same worktree interpreter. Keep the challenge results independent
of any further tuning. To play a single level in every seat, use
`--policies learner`, `standard`, `tactical` or `strategist` with the trial
runner. Use `navigator` for the fifth level. The default is Strategist.
The original experimental names
`cheap` and `enhanced` select Standard and Tactical respectively.
The rubric, challenge and transfer scripts score all five levels. The
ladder keeps its original four-player lineup by default. Select two
or four distinct levels for a different comparison. Only the Navigator
seat gets its own unordered registration profile in a mixed game.

```powershell
$py = '.venv/Scripts/python.exe'
& $py -m scripts.local_ai_eval --policies navigator --seats 4 --games 2 --seed 29921 --timeout 1800
& $py -m scripts.local_ai_ladder --levels strategist navigator --blocks 2 --seed 29931
& $py -m scripts.local_ai_ladder --levels standard tactical strategist navigator --blocks 1 --seed 29941
```

To generate new combinations of mana costs, attackers, blockers and life
totals, run `python -m scripts.local_ai_transfer --seed 2026122983 --per-family 60 --output local/transfer.json`.
This samples new inputs from five known mechanics. Change the seed on
a frozen pilot for another independent parameter sample. The report includes
the exact generated input fingerprint and exclusions made before scoring.

The rubric scores one binary objective per synthetic position with real
form controls. Seat and menu permutations expose sensitivity. They do not
multiply the independent sample size. Lock the policy before using the
held-out split. Once a failure influences tuning it becomes regression
evidence and a fresh holdout is needed for an independent estimate.

The ladder rotates each difficulty through every seat on the same deal,
without changing which deck goes first. Its Markdown scorecard and JSON
results appear in the printed folder. A level winning more on a small
rotation does not establish human strength. To evaluate that claim, recruit
consenting players, stratify by recent experience, blind them to difficulty,
balance decks and initiative, and compare win share and play time with a
matched human-only table. Do not infer human ratings from AI self-play.

### Compare one challenger

To compare the enhanced policy with three cheap opponents, run the
following from the same environment. Each block plays a control and
four games changing only one pilot at a time. Read `scorecard.md` and
`summary.json` under the printed directory. One worker is sufficient.

```powershell
.\.venv\Scripts\python.exe -m scripts.local_ai_benchmark --blocks 2 --seed 29501 --workers 1
```

The reference win share is 25% across a complete four-seat rotation
without draws. Deals, deck assignments and initiative are fixed within
a block. Treat the deal as the independent sample. Compare rejection
counts, CPU decision time and action patterns alongside the match results.
The outcome report excludes incomplete blocks from paired rates and retains
the failures. Do not use a run with mixed source fingerprints for ranking.

Test the browser with `MTG_LOCAL_AI_LIVE=1` and
`MTG_AUTO_PASS_EMPTY_PRIORITY=1` in its isolated headless test environment.
Run `npm --prefix web run e2e -- local-ai.spec.ts --trace off` after
the [Windows instruction check](../operations/local-app.md#codex-deck-and-player-instructions).
Avoid sharing private traces. See [the contract matrix](../reference/protocol.md#local-ai-decisions).

### Navigator experiments

Keep the worktree interpreter and pinned database from the local evaluation
above. Run the offline checks on a stable source snapshot. Use a fresh
directory on each attempt.

```powershell
$py = '.venv/Scripts/python.exe'
& $py -m pytest -q tests/test_local_ai_next.py tests/test_local_ai_profile.py tests/test_local_ai_policy.py tests/test_local_ai_race.py
& $py -m scripts.local_ai_gauntlet --split tune --with-presets --seats 2 --deals 2 --workers 1
& $py -m scripts.local_ai_gauntlet --split tune --with-presets --seats 4 --deals 1 --workers 1
& $py -m scripts.local_ai_next_challenge --freeze --lock local/checks/known.json
& $py -m scripts.local_ai_next_challenge --lock local/checks/known.json --natural --output local/checks/known-run.json
& $py -m scripts.local_ai_transfer_challenge --freeze --lock local/checks/extra.json
& $py -m scripts.local_ai_transfer_challenge --lock local/checks/extra.json --natural --output local/checks/extra-run.json
```

The challenge verifies one successful and one unsuccessful legal line for
each start. A fresh cursor supplies definitions and events after setup.
The grade depends on the resulting state. Removing `--natural` also tests
seat and menu variation. These repetitions are correlated. A position
used to improve a policy becomes a regression, even if it was originally
hidden. Test genuine transfer with new lists and new situations.

The gauntlet plays a Strategist control and replaces each seat in turn
on the same seed and ordered lists. The engine can draw different cards
after the first different choice. Count a block only when every game
has a sound terminal result. Keep an independent log of rejections,
engine faults and interruptions. Do not convert a game with repeated
combat damage into a pilot victory, even if the actor reports a winner.
For a final run, freeze the policy and source first, use `--split final`
with each seat count and keep the complete schedule. Review paired gains
and losses, starter bias, deck concentration and clustered uncertainty.

For capacity, run
`python -m scripts.local_ai_capacity --tables 10 --out local/checks/capacity.json`
with that interpreter. This starts isolated in-process HTTP rooms on one
server with real controller workers and persistence. It omits browser
rendering and image requests. Compare accepted commands, per-seat choices,
time between commands at the same table, queue, execution, storage and
peak process memory. Phase reports separate CPU spent inside rules,
persistence, receipt indexing and view projection from wall time. The
heartbeat measures extra delay in waking a task on the server event loop.
The command and phase percentiles cover overlapping periods. Do not add
them. An interrupted checkpoint establishes only observed progress.

For the chapter, run the focused `test_campaign_*`, `test_local_ai_preview`
and `test_local_ai_native` modules on an installation with the current
extension. Keep the unmodified public and private deck inputs separate
from campaign content.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m scripts.campaign_content_audit --help
& $py -m scripts.campaign_balance --help
& $py -m scripts.campaign_playthrough --starter goreclaw --route mixed --seed 530701
& $py -m scripts.campaign_playthrough --starter isamaru --ally selesnya --siege --route raid --seed 530787
& $py -m scripts.local_ai_parallel --tables 10 --workers 4 --replay-rounds 50
& $py -m scripts.local_ai_corpus --manifest web/src/localAiDecks.json --commands 48
```

The playthrough uses an isolated real HTTP guest, persisted games and
a projected local policy in place of the visitor. It exercises only
server interfaces. Keep human playtest observations, scripted rewards,
actual game results and structural scheduler trials in separate reports.
For the full browser journey use the pinned catalog and an isolated
headless context. Set `MTG_CAMPAIGN_LIVE=1` for the opt-in game test.

```powershell
npm --prefix web run e2e -- campaign.spec.ts campaign-presentation.spec.ts --workers=1 --trace off
```

The parallel harness creates independent application processes with
separate stores. Add `--port 8150` and supply a current `web/dist` for
the optional loopback observer. Each worker needs one additional port.
Use Ctrl+C or a `STOP` file in the printed run directory to end the viewer.
Without a viewer the process exits after the last receipt. At most one
seat commits a granted move at a time in an ordinary game. The separate
planning stress test releases all captured seat requests together. It
measures waiting time, computation, mismatches and missed budgets without
submitting the replays. The optional `--replay-mode threaded` instead
measures unbounded thread contention. Interpret `games_clean` and the
combined `clean` flag separately.

For a private collection, substitute `--store <offline-copy-of-server.sqlite3>`
for a manifest. The scanner uses a read-only query on deck definitions,
deduplicates by roster, and emits aggregate numbers. Removed entries are
excluded unless explicitly requested with `--include-removed`. A bounded
opening checks decision coverage. Do not count a command limit as a game win.

Training is optional. `python -m scripts.train_local_ai collect --games 30 --workers 2 --out local/checks/training`
generates public numeric rows from development self-play. Verify clean
engine outcomes and source consistency before running
`python -m scripts.train_local_ai fit --out local/checks/training`.
The fit reserves whole games by seed and compares log loss with a
uniform predictor. Inspect results by the number of live seats. Rows
from a single game are correlated, including after an elimination. A
pooled improvement alone does not support using the fit in a full pod.
Only add `--export` when intentionally replacing the
tracked coefficients. Never use the evaluation lists for training.

`python -m scripts.local_ai_arena --pool development` prints the
predeclared comparison schedule with no provider call. An authorized
operator can use the separate `scripts.local_ai_codex_match` runner after
the [Windows instruction check](../operations/local-app.md#codex-deck-and-player-instructions).
Its explicit `--play` switch consumes account allowance for the specified
opponent seats only. Keep credentials, instruction pins and private
traces out of the repository. Score ordered receipts via
`python -m scripts.local_ai_arena --pool development --score <receipt-directory>`.
Use `--pool final` only for the separately frozen primary comparison.

### Scripted pilot fixtures

Deterministic pilot fixtures submit the selected offered price and its current
payment selectors. Fixed exile collections use the exported cardinality and
legal references; they do not depend on a card label or a legacy price kind.
The conservative pilot skips an exile payment when all optional target groups
are empty and chooses a nonempty legal target group when making that payment.
Kernel validation remains authoritative for every submitted choice.

Historical harvest receipts retain separate trusted-card and capability-closed
card gains. Reviewed and mixed compatibility views contribute to the historical
trusted-card total. Current delivery measurements and the card floor use net
distinct capability-closed cards; compare the matching receipt field without
rewriting either historical metric. Calibration and forecast corrections use
the recorded probe's gain basis; older probes retain their trusted-card basis.

Tests that reuse another test module's methods import that module and reference
its class through the module. Importing a helper `TestCase` class into a module
global makes unittest collect it again. Shard validation rejects that duplicate
collection boundary before launching a matrix.

Long native composition tests are divided along coherent rules owners so the
existing `loadfile` workers can schedule separate modules. Shared fixture and
action helpers remain in a non-`TestCase` mixin referenced through its module.
Partitioning preserves every scenario and assertion; it changes neither the
fixed worker budget nor the primary ownership rule.

Scheduler ranking fixtures explicitly satisfy unrelated interaction exit debt
when testing harvest ranking or measurement freshness. Dedicated assurance tests
retain the current inventory and set their own debt boundary; live corpus growth
must not silently change the premise of an unrelated ranking test.

For a semantic scope expansion, select the reachable boundaries that can change
the result. Bounded stateful or property exploration should cover meaningful
sequences around control changes, ability removal and restoration, source
departure and reentry, replacement choices, save/load, and rollback where
applicable. Retain a minimized failing sequence as a readable regression. The
[rules assurance model](../rules/assurance-model.md) owns the expected-behavior
contract and semantic distinctions; the
[interaction guide](interaction-coverage.md) owns composition selection.

### Shared trigger checks

The compiler census calls `validate_trigger_contracts` on each compiled card
before dividing records into full and Commander views. This reuses the normal
parse. The checks compare printed trigger clauses with the event, controller,
combat condition, declaration grouping and turn limit. For the supported
optional damage-counter clauses the census also starts from the printed line,
so a disappearing node fails the check. A comparison against one branch of
an alternative condition cannot establish a restriction on every branch.

Add a shared check when the same printed condition has the same meaning on
every matching card. Use a focused game to test timing, intervening choices,
visibility or replay. The shared compiler checks cannot establish those
runtime properties. Keep stable test names when consolidating repeated
capability withdrawal and mutation assertions in the shared native fixture.

## Bounded match readiness

Match readiness is a separate incremental milestone, not an inference from card
closure. `tests/test_commander_match_readiness.py` owns the small source-
controlled reference table over the maintained Mishra and Zimone decks and the
existing format, trust-closure, server-session, browser-soak, and replay owners.
It labels every scenario as reviewed-compatible or a rules-runtime fixture; it
does not claim strict capability-only readiness. The bounded scenario set
covers natural completion, supported legal-action availability, private choices
and principal-correct projection, reconnect or save/load during a pending
decision, exact replay, and classification of every unsupported-rule stop.

An expected declared unsupported interaction is a coverage limitation. An
unexpected failure inside a claimed supported scenario is a defect even when
mutation failed closed. The reference set grows independently of the corpus;
neither every card nor every deck must satisfy the milestone before the next
safe rules harvest. The maintained decks are Commander-legal and reviewed-
compatible, while strict readiness remains blocked by the incomplete format
capability inventory plus current missing, legacy/mixed, and unbound per-card
program dependencies described by the
[trust-closure contract](../architecture/trust-closure.md).

During iteration, run the new/focused tests and adjacent impacted modules. The
deterministic `scripts/quick_gate.py` classifier includes both committed and
working-tree changes and selects the relevant modules, functional shards, and
validation commands. Its dry-run output is reviewable before execution.

The ordinary merge authority is the public pull-request workflow for the exact
head SHA. Twelve duration-ordered Ubuntu functional shards run in parallel with generated
and architecture checks, package/clean-install validation, focused or complete
Windows coverage, and an isolated headless browser smoke or full journey set.
The stable `PR / Certification` job fails closed unless every required job
succeeds. Compact `main` smoke catches integration mistakes after merge; the
nightly workflow owns the strictly certified cross-platform shard matrix, full browser journeys,
large deterministic property budgets, mutation/soak checks, current Oracle
censuses, and dependency audits.

Use `scripts/local_merge_gate.py` for releases and exceptional high-risk
persistence, replay, privacy, or packaging work, not as the default inner loop.
See the [CI pipeline guide](../development/ci-pipeline.md) for shard ownership,
two-slot worktrees, and recovery commands. The generated
[platform status](../development/ci-pipeline.md#generated-reports) remains the source for
current counts.
