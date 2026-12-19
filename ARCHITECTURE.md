---
title: "Architecture"
status: "current"
authoritative_source: "repository manifests and runtime owners"
verified: "2026-12-01"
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
| Rules | The Python `CommanderEngine` and typed rules owners validate costs, targets, timing, replacement effects, triggers, and game mutations. Each match has one serialized command owner. [Rules engine](quorune/README.md) |
| Card inputs | Managed Scryfall imports supply Oracle text, rulings, and image references. SQLite snapshots pin the data used by a match. Tracked rules indexes pin the supported Comprehensive Rules source. [Local card data](data/README.md) · [Rules metadata](rules/README.md) |
| Durable games | Game Record v3 stores checkpoints, rules descriptors, and command and event journals. Replay verifies saved hashes and reconstructs the game through the rules engine. [Game Record](docs/reference/game-record.md) |
| Development | Setuptools packages Python. npm manages the web build. Python unittest, Playwright, and GitHub Actions exercise rules, protocol, replay, and browser behavior. [Contributing](CONTRIBUTING.md) |

An optional pilot client can choose among the same legal actions as a human
player. The server validates the action and applies the typed rules.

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
