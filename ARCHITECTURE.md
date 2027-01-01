---
title: "Architecture"
status: "current"
authoritative_source: "repository manifests and runtime owners"
verified: "2027-01-01"
audience: "engine, server, browser, and rules contributors"
maintenance: "hand-maintained"
concern: "architecture-portal"
---

# Architecture

[Project README](README.md) · [Implement a card](docs/extension/card-implementation.md) ·
[Documentation map](docs/index.md)

## Stack and ownership

| Layer | Technology and responsibility |
| --- | --- |
| Browser | React and TypeScript, built with Vite on Node.js. The UI renders each player's authorized view, submits issued actions, and receives live updates. [Web client](web/README.md) |
| Transport and rooms | CPython 3.12, FastAPI, and Uvicorn. HTTP handles identity, rooms, decks, and action requests. WebSockets stream updates. SQLite stores server-side accounts and lobby data. [Server](server/README.md) |
| Rules | Each match uses its explicitly admitted backend. The shared Rust `Game` owns native state, decisions and transactions; the Python `CommanderEngine` remains the reference and compatibility backend. Each match has one serialized command owner. [Native authority](docs/adr/0184-native-gameplay-authority.md) · [Python rules](quorune/README.md) |
| Card inputs | Managed Scryfall imports supply Oracle text, rulings, and image references. SQLite snapshots pin the data used by a match. Tracked rules indexes pin the supported Comprehensive Rules source. [Local card data](data/README.md) · [Rules metadata](rules/README.md) |
| Durable games | Game Record v3 stores checkpoints, rules descriptors, and command and event journals. Replay verifies saved hashes and reconstructs the game through the rules engine. [Game Record](docs/reference/game-record.md) |
| Development | The root Cargo workspace owns Rust builds, tests and dependency boundaries. Setuptools packages Python and its Rust extension; npm builds the browser. Cargo tests, Python unittest, Playwright and GitHub Actions exercise rules, protocol, replay and browser behavior. [Contributing](CONTRIBUTING.md) |

An optional pilot client can choose among the same legal actions as a human
player. The server validates the action and applies the typed rules.

## Rust ownership

The [workspace manifest](Cargo.toml) pins shared dependencies, profiles and
lints. The [executable dependency policy](xtask/architecture.json) controls
allowed package edges and keeps Python bindings out of the native engine.
Run `cargo run --locked -p xtask -- arch` after changing a package boundary.
The native CI lane and Rust quick-gate plan run the same checker.

Implementation crates target 5,000–15,000 lines of authored production Rust.
Inventory tests, generated code and examples separately, while retaining each
package's full source total. Small foundations and composition facades can stay
below that range. Larger existing owners remain measured architecture debt;
recursive schema types need an explicit dependency-based justification for an
exception. Keep the graph wide and shallow: stable values at the bottom,
sibling mechanic owners above them, and thin composition packages at the top.
The architecture check enforces the production ceiling on new packages and
reports existing oversized owners as explicit legacy debt. Its
`all_crates_within_budget` result remains false until that debt is removed;
a passing dependency check does not mean every existing crate meets the ceiling.
Each debt entry has a measured production-line ceiling that prevents growth.
Ratchet that ceiling down after an extraction and remove the entry once its
owner meets the workspace limit.
The inventory retains full physical totals and separates tests, generated
sources and examples using a conservative lexical estimate.
Split at ownership and change boundaries, preserving one implementation for
each rule and the existing serialization, event-order and admission contracts.

| Owner | Responsibility and boundary |
| --- | --- |
| `np-game-types` | Shared identities, card/object/turn vocabulary, target addresses and pure errors. It depends on serde, with no mutable state or execution machinery. Runtime reexports preserve caller paths. |
| `np-mana` | Pure mana search, payment solving and ordered production. It has no external dependencies or game state. The runtime reexports its existing module paths. |
| `np-rule-kernel` | Stateless rule algorithms, priority helpers, projection patches and generated wire contracts. It depends on the mana solver and has no live game state. Runtime paths reexport the canonical implementations. |
| `np-program-queries`, `np-program-costs`, `np-program-combat`, `np-program-events`, `np-program-targets`, `np-program-permissions` | Immutable mechanic descriptors and local validation. Sibling owners use query vocabulary and stable game types; permissions also use cost contracts. They never depend on the runtime, compiler or parent program assembly. |
| `np-card-program` | Immutable card and ability definitions, descriptor validation, supported-composition admission, source receipts and indexed program queries. It composes descriptor packages and shared values without live game state, execution or the compiler. |
| `np-rules-native` | Authoritative native game, rule execution, transactions, observations and the standalone runner. It consumes admitted program packs and pure mana algorithms. Its catalog wrapper accepts a sealed `VerifiedPack`; live-object bindings and payment receipts remain here. |
| `np-lowering-input` | Captured inputs, borrowed lowering context, provenance and strict diagnostics. It owns no grammar dispatch. |
| `np-lower-queries`, `np-lower-targets`, `np-lower-costs` | Predicate/quantity grammar, target declarations and primitive price grammar. Context-dependent spell and ability composition remains in the parent compiler. |
| `np-lowering` | Offline captured CardProgram lowering and strict projection. It consumes `np-card-program` and shared values directly. Its normal, build and test dependencies exclude the runtime. Header validation, keyword evidence and printed headings have separate private module owners. |
| `np-engine-conformance` | Composed compiler-to-game tests using public compiler and runtime APIs. It owns tests that lower captured inputs and then execute games; this keeps runtime dependencies out of compiler unit tests. |
| `np-ai` | Actor-visible encoding, evaluator contracts, heuristic policy and coach diagnostics. Policy consumes issued observations and read-only advice; legality and mutation remain in the engine. |
| `np-native-cli` | The `np_native` executable composes runtime and heuristic policy. Its arguments and output contracts remain stable; standalone builds select this package. |
| `np-sim` | Headless simulation, benchmark schedules and verified recording, using the same game and actor contracts. |
| `null-priority-game-api` | Command intake, authorized browser views, persistence and historical-record adaptation. HTTP and SQLite remain in this host-facing package. |
| `np-python`, `null-priority-python-host`, `null-priority-pyo3-poc` | Python extension and host/benchmark adapters. Bindings depend toward the engine or game API. |
| `np-browser-rules` | WebAssembly helpers with an optional pure-runtime projection dependency. |
| `xtask` | Dependency checks, source inventory, build measurements and projection/parity tooling. It does not depend on the engine. |

`np-card-program` owns one definition and admission authority shared by lowering
and execution. Its `ProgramRegistry` provides immutable indexed queries.
`VerifiedPack` proves the existing digest, provenance, source-slot, derivative
and supported-composition checks succeeded. `InspectionCatalog` supports
compiler diagnostics and private execution-test fixtures without granting the
authority to start a game. Production runtime catalogs accept only checked
pack bytes or a `VerifiedPack`; they expose no mutable registry access.

The runtime's `game::artifacts` paths reexport the canonical definitions for
compatibility. Its small binding modules retain operations that need a live
object, paid-cost evidence or current game facts. The program crate's
`event_spec`, `layer_spec`, `combat_spec` and `permission_spec` modules describe
rules; runtime event, layer, combat and action owners apply them. The shared
`vocabulary` modules hold pure mechanic predicates, with no state mutation.

```mermaid
flowchart TD
    CLI["np-native-cli"] --> AI["np-ai"]
    CLI --> RUN["np-rules-native"]
    SIM["np-sim"] --> AI
    SIM --> RUN["np-rules-native"]
    AI --> RUN
    CONF["np-engine-conformance"] --> LOWER["np-lowering"]
    CONF --> RUN
    LOWER --> PROGRAM["np-card-program"]
    RUN --> PROGRAM
    RUN --> MANA["np-mana"]
    PROGRAM --> TYPES["np-game-types"]
    LOWER --> TYPES
    RUN --> TYPES
```

Arrows point from a package to its dependency. Host adapters depend toward the
runtime or compiler; neither lower layer depends on an adapter. A compiler-only
test build does not compile execution. A runtime-only implementation edit does
not invalidate compiler or program units. Changes to shared program contracts
still rebuild their consumers, and a clean simulator build still needs both
program admission and execution. Keep runtime performance measurements separate
from build measurements because crate boundaries can affect optimization.

Cargo does not run dependency unit tests when testing a consumer. Run program,
compiler, runtime and composed conformance tests at their respective boundaries.
Package changes also require source-receipt, distribution and test-selection
updates.

See the [native build guide](rust/rules-runtime/README.md#measure-builds-and-profile-the-runtime)
for focused commands, build timings and runtime profiling.

## From a click to a replayable move

1. The server derives the player or spectator from the authenticated transport.
2. The game actor routes the submitted capability and choices to the session.
3. The engine rechecks legality, then applies the rules transaction and records
   its command and events. The actor persists accepted moves before acknowledging
   them.
4. The server projects the result per principal and streams authorized changes.
5. Replay verifies the recorded command against the pinned rules, card data, and
   semantics.

[Server runtime](docs/architecture/server-runtime.md) · [Visibility](docs/architecture/visibility.md) ·
[Protocol](docs/reference/protocol.md) · [Replay](docs/architecture/replay.md)

## Semantic compiler and card coverage

The compiler reads an exact Oracle record and its rulings from the configured
card snapshot. It identifies card faces, ability slots, and source spans, then
lowers recognized clauses to typed Oracle IR nodes. Those nodes specify costs,
targets, timing, choices, events, and effects. Unsupported material remains a
residual with its source location.

A **CardProgram** groups the compiled abilities for one Oracle ID. It carries
source fingerprints, residuals, capability dependencies, and trust evidence.
Strict preflight admits a card only when its material rules are represented,
the source and rule pins match, and each required capability binds to a
verified runtime handler and its dependencies. The engine executes those
descriptors through typed owners.

| Result | Meaning |
| --- | --- |
| Fully covered for trusted play | Every material ability has executable coverage, and the required bindings are current for the source and profile. |
| Partially covered or unsupported | At least one material clause lacks a typed representation or a supported execution path. |
| Missing or stale trust evidence | An existing interpretation has an invalid source pin, handler binding, or capability dependency. |

Card coverage concerns executable behavior. Commander legality and deck
admission also apply their separate setup, profile, and deck rules.

[Compiler README](quorune/compiler/README.md) · [CardProgram details](docs/architecture/card-programs.md) ·
[Current coverage](docs/development/ci-pipeline.md#generated-reports)

## Loops and priority

The game actor offers bounded shortcuts for witnessed repeats. The approved
prefix can use native commands or a replay-checked compact projection. A
player can choose a witnessed priority window. At that point the engine
reopens ordinary play. See the [repeat and replay contract](docs/architecture/replay.md#repeated-actions).

## Implement a card

Start with [the walkthrough](docs/extension/card-implementation.md). It covers
inspecting a pinned card, reusing or extending a semantic mechanic, proving
native behavior, and checking strict deck admission. Use the
[architecture audit](docs/development/ci-pipeline.md#generated-reports) to find the current owner
before adding another runtime path.
