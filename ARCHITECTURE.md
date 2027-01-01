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

| Owner | Responsibility and boundary |
| --- | --- |
| `np-game-types` | Shared identities, card/object/turn vocabulary, target addresses and pure errors. It depends on serde, with no mutable state or execution machinery. Runtime reexports preserve caller paths. |
| `np-mana` | Pure mana search, payment solving and ordered production. It has no external dependencies or game state. The runtime reexports its existing module paths. |
| `np-rules-native` | Authoritative native game, immutable catalog admission, rule execution, transactions, observations and the standalone runner. It consumes `np-mana` and enables `np-game-types` with native gameplay. |
| `np-lowering` | Offline captured CardProgram lowering and strict projection. It consumes the engine's checked artifact façade. Header validation, keyword evidence and printed headings have separate private module owners. |
| `np-ai` | Actor-visible encoding, evaluator contracts and coach diagnostics. The current heuristic `game::policy` implementation still belongs to the runtime. |
| `np-sim` | Headless simulation, benchmark schedules and verified recording, using the same game and actor contracts. |
| `null-priority-game-api` | Command intake, authorized browser views, persistence and historical-record adaptation. HTTP and SQLite remain in this host-facing package. |
| `np-python`, `null-priority-python-host`, `null-priority-pyo3-poc` | Python extension and host/benchmark adapters. Bindings depend toward the engine or game API. |
| `np-browser-rules` | WebAssembly helpers with an optional pure-runtime projection dependency. |
| `xtask` | Dependency checks, source inventory, build measurements and projection/parity tooling. It does not depend on the engine. |

The `game::artifacts` namespace currently includes both immutable descriptions
and validation that calls runtime owners. It is not an independent data crate.
Separate those responsibilities before extracting a shared program package;
keep checked catalog construction and one authoritative transaction owner.
Module extraction preserves public imports and serialized forms. Package
extraction additionally requires source-receipt, distribution and test-selection
updates. Cargo does not run dependency unit tests when testing a consumer.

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
