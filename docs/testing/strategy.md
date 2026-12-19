---
title: "Testing strategy"
status: "current"
authoritative_source: "tests, quick gate, sharded PR certification, and nightly assurance"
verified: "2026-08-12"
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
