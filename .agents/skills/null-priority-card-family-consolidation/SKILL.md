---
name: null-priority-card-family-consolidation
description: Make the next Null Priority card easier to implement by following existing owners and consolidating repeated behavior. Use for a card authoring lookup, a bounded consolidation goal, card architecture refactors, and shared compiler, choice, runtime or Rust contracts.
---

# Null Priority card family consolidation

Make another consumer of a supported mechanic cheaper to maintain. Preserve the
engine, CardProgram, admission and independent assurance boundaries. Deliver a
bounded source change with actual migrated consumers; a candidate inventory alone
does not complete an implementation request.

## Read the hub, then the relevant spoke

| Assignment | Read |
| --- | --- |
| Set or resume a recurring consolidation goal | [Goal loop](references/goal-loop.md) |
| Find an owner, verify a caller or plan impact | [Ownership and callers](references/ownership.md) |
| Identify a family and its existing owner | [Mapping](references/mapping.md) |
| Implement or migrate consumers | [Implementation](references/implementation.md) |
| Coordinate claims, packets and handoffs | [Coordination](references/coordination.md) |
| Schedule or defer checks | [Verification](references/verification.md) |
| Consider native consolidation | [Rust boundary](references/rust.md) |
| Maintain the skill or assess its design | [Design sources](references/design.md) |

Do not preload every spoke. Give a worker this hub, its one primary spoke, scoped
instructions, and an exact task packet. Read an additional spoke when its decision
arises. Keep full Oracle clauses and relevant rulings in the evidence; compact
coordination does not authorize truncated behavior contracts.

## Start with the next card

Use the [card implementation guide](../../../docs/extension/card-implementation.md).
Every card—regardless of provider or queue—follows the single neutral route:
`explain → compile → audit → card pieces → mechanic owner → verify`.
Take one complete clause from the pinned card, find one working consumer and its
compiler, choice or runtime owner, and follow that route to its focused witness.
Extend or compose a supported contract. For a material difference, keep it explicit
and follow the guide for the smallest authorized extension. For repeated cleanup,
set one scoped goal and work the highest-ranked ready contracts, recording
checkpoints as you continue under the existing authorization.

## Establish scope and source

1. Follow root and scoped `AGENTS.md`, `ARCHITECTURE.md`, the existing
   [code-health guide](../../../docs/development/code-health.md), and the
   authoritative ownership/impact policies. Trace the relevant definitions and
   callers in the current worktree, including dynamic and native consumers.
2. Record the exact baseline, current patch identity, owned paths, target and
   current user authorization outside Git. Preserve other workers' edits. Do not
   infer publication, persistent campaigns, installation or CI permission.
3. Set the run's execution mode from the current user's scope. Normally use the
   repository's focused local checks and CI policy. An explicit source-authoring
   restriction applies to every worker, including preflight, imports, builds,
   generators and skill validation. Record future obligations without executing
   them. The skill creates no permanent exception.
4. Treat legacy `P1`/`P2`/`P3` labels strictly as work-queue metadata, not
   implementation categories or module boundaries. Legacy numbered or wave
   buckets (such as `semantic_runtime_helpers_NN`, `p2_wire_*`, `p2_b*`, or
   `wNN`) are migration sources to be retired into mechanic-named owners, not
   enduring ownership tiers or blanket rename targets. Register face handlers
   through the single neutral `FaceHandler` route in
   `quorune/compiler/p2_face_registry.py` (`register_face_handler`,
   `discover_face_handlers`, `dispatch_face_handlers`,
   `load_face_spec_handlers`); the former `card_face_finalization.py` per-card
   list is retired. Keep this skill strictly provider-neutral; do not maintain
   duplicated provider-specific copies.

## Run one coherent family through the hub

Map repeated responsibility and meaningful differences before choosing an
abstraction. Prefer an established owner. Distinguish a new mechanic from another
consumer, historical compatibility, and a genuinely exceptional card.

Assign the shared contract to one writer. Give dependent workers its agreed
interface and disjoint consumer claims. Use short packets and source coordinates,
not the conversation history or raw audit. Reuse adjacent context when useful.
Parallelize independent discovery or established consumers only when it reduces
work; centralize shared manifests, integration and test scheduling.

Author one bounded contract and named consumers. Keep unsupported neighbors
closed. Remove superseded implementation only after accounting for public imports,
dynamic registrations, fixture discovery, monkeypatch targets and historical
records. A source-authored canary is not a proven mechanism: under a no-verification
scope keep the migration bounded and label it unverified.

The hub joins affected selectors and generator obligations through existing
policies, integrates the coherent candidate, and sends one deduplicated plan to
the existing test controller. Workers do not each repeat the same suite. In normal
execution require the established canary and
[acceptance contract](../null-priority-card-throughput/references/acceptance.md)
before dependent expansion. Keep independent review and every required witness.

## Finish with evidence and an actual patch

Use the existing
[candidate template](../../../tools/code-health/candidate-template.json) in the
external evidence directory. It is a derived work ledger, not a capability or
ownership registry. Keep leads, source-reviewed candidates, authored changes and
accepted changes distinct.

Report migrated consumers, removed competing owners, residual exceptions,
compatibility decisions and deferred obligations. Measure additions and deletions
across Python, Rust, bridges, specifications and tests; separate documentation,
generated output and fixture data. Report net change rather than only removed
blocks. Do not attribute shared infrastructure to each card or claim token,
performance, coverage or correctness gains without corresponding evidence.

Return the complete patch including new files, a compact ledger, and an exact
resume point. Preserve the current user's commit, push and CI boundaries. For
authorized publication, hand the pinned candidate SHA to the nonblocking
asynchronous publication lane described in
[Coordination](references/coordination.md#nonblocking-asynchronous-publication-lane)
so development continues unblocked while pre-push hooks and CI run. Itemize
the source inspection and any separately authorized mechanical checks actually
performed. Report deferred tests, application behavior, gameplay acceptance and
publication status separately. An authored patch remains unverified wherever
the required verification cohort has yet to run.
