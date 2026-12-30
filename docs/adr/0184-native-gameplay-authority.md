---
title: "ADR 0184 — Give each game one rules owner"
status: "ADR"
authoritative_source: "game command, observation, artifact and replay boundaries"
verified: "2026-12-30"
audience: "rules, application and tooling contributors"
maintenance: "hand-maintained"
adr_id: "0184"
decision_status: "accepted"
date: "2026-12-30"
---

# ADR 0184 — Give each game one rules owner

## Context

The Python engine owns a live object graph. Some Rust operations work
on detached values. Others read Python containers or call host methods.
The resident pass path stages a bounded checkpoint update. Neither an
exported function count nor a successful pass shows who resumes a
replacement, pays a cost, or resolves a stack object.

A card can compile to structured data and still require a live registry
or a Python predicate. A hand-authored alternative implementation in a
benchmark would introduce a second set of rules and obscure that gap.

## Decision

Use one authoritative match per backend. The native match lives in the
`native-game` feature of the [rules library](../../rust/rules-runtime/README.md).
Both the application adapter and the standalone runner must call the
same native command, scheduling and observation services. Build the
standalone selection without the Python feature. Select a backend
explicitly when admitting or reopening a game. Pin the backend and artifact
identity for the life of the save. An interrupted native operation must
resume with its native continuation, or stop with a diagnostic.

Keep Oracle authoring and verified compilation offline. Derive the runtime
data from the [CardProgram contract](../architecture/card-programs.md).
Reject a missing operation or unsupported combination before admitting a
strict game. Bind the diagnostic to the source, face, ability, capability
and execution path. An unverified sibling never disappears from the
admission check.

### Canonical owners

- State owns object identity, incarnations, zone membership, player state,
  linked information, randomness and snapshot restoration. Printed definitions
  are immutable. State changes retain the required last-known information.
- The scheduler owns turn order, priority, the stack, pending work and
  decision resumption. A policy chooses among authorized legal responses.
  Hiding a strategic alternative from a policy cannot change game legality.
- One action owner checks legality and payment at offer and commit.
  One damage pipeline accepts combat and effect proposals. One replacement
  pipeline orders competing choices. Trigger discovery consumes committed
  facts in the correct order. Derived characteristics use one layer and
  dependency evaluator.
- Native observations enforce [visibility](../architecture/visibility.md).
  Private snapshots, unsanitized events and administrator inspection stay
  outside the player interface. The host authenticates principals and
  serializes writes. Rust validates game identity, version, authority and
  selections. An invalid response cannot consume a random outcome or
  partially commit a rule.
- Persistence binds the accepted result and command identity before
  acknowledgment. A native checkpoint has its own version. Opening a
  [Game Record](../reference/game-record.md) requires proven support for its
  format, supplements and behavior. Reject unsupported records unchanged.

### Evidence and retirement

Keep separate counts for captured fields, native mutation owners, executed
effects, fully supported cards, application reachability and independent
certification. Reconcile new and corrected behavior with the immutable
baseline. Partial behavior has its own witnesses and remains in scope.

Retire a reference path only after its replacement has differential and
independently justified behavior checks, strict standalone execution,
verified bindings, rollback, replay and privacy checks. Keep a reference
fixture for regressions. A module that still calls a Python predicate is
part of the mixed runtime regardless of its filename.

## Alternatives

Maintaining synchronized Python and Rust objects on each move would
duplicate mutation order, rollback and visibility. Translating functions
that still receive globals, callables or interpreter-owned values could
reduce latency while preserving the dependency. A separate reduced-rules
self-play engine would measure a different product.

## Consequences

This decision establishes boundaries for incremental migration. Existing
games continue on their admitted backend. A new mechanic needs an explicit
native representation and runtime evidence to be advertised as native.
An artifact compiler change can invalidate prepared data without changing
runtime code. Conversely, an execution correction can require replay and
compatibility review even if the printed template did not change.
