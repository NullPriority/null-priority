# Plan one coherent verification cohort

Use this spoke for the hub or test controller. The
[development workflow](../../../../docs/development/agent-workflow.md#verify-and-finalize),
[testing strategy](../../../../docs/testing/strategy.md),
[assurance model](../../../../docs/rules/assurance-model.md) and
[acceptance contract](../../null-priority-card-throughput/references/acceptance.md)
remain authoritative. Minimize repeated launches and setup while retaining every
required scenario and gate.

## Honor execution mode before invoking anything

Normal execution follows the repository's focused local checks and impact-selected
CI route. An explicit user restriction on tests or verification also covers
collection, application imports, startup, compilation, lint, builds, benchmarks,
architecture gates, generated-output refreshes, skill validators and nominal
preflight. Do not infer an exception from a command's short duration or dry-run name.

In that source-authoring mode, inspect source and policy files as data. Record
future commands and obligations as deferred. Do not execute a plan to discover its
output when that execution is prohibited. Do not synthesize passing results,
receipts, fingerprints, accepted cards or a proven canary. Resume verification
only when the current scope permits it.

## Derive the affected set once

For an executable candidate, the hub uses the normal quick-gate/impact interface
and joins `platform/change-impact-policy.json` with
`platform/generated-artifacts.json`. Worker selector suggestions supplement this
authority; they never replace it.

Include the owning compiler class when grammar changes, real-Oracle/composition
consumers when a leaf exclusion is promoted, and the existing inventory ratchet
when semantic-handler or component registration changes. Include native parity,
ABI, fixture/database, replay/privacy, packaging and documentation obligations
when the changed contract selects them. Use scoped policies for exact selectors.

Keep semantic distinctions explicit: common positive path, meaningful negative
neighbors, malformed input, errors, identity/lifetime boundaries, ordering,
rollback and visibility. Independent expected outcomes remain independent.
A single generic happy path does not qualify all migrated cards.

## Deduplicate launches with provenance

Build a union of required checks for the coherent family after integration.
Deduplicate exact duplicate requests only within the same execution identity.
Treat a broader selector as covering a narrower request only when the actual
runner's collected identities and applicable policy establish that containment.

Record for each cohort:

- Exact candidate commit, or baseline plus complete patch identity while uncommitted.
- Selector list, parameterization and execution order when material.
- OS, interpreter, dependency environment, profile and runner configuration.
- Native binary/ABI/features and relevant source/build identities.
- Catalog, rules, rulings, fixtures, registry and generated input identities.
- Commands, process/log locations, completion, exit status and numeric outcomes.

A matching test name under another platform, profile, backend or fixture is not
duplicate evidence. Avoid mixing cohorts with incompatible setup or shared mutable
resources. Batch only what the runner can execute without changing fixture lifetime
or expected isolation. Preserve scenario identities and per-case failure reports.

## Execute only at meaningful boundaries

In normal work, qualify one new shared mechanism with its focused canary and
owning tests before broad dependent expansion. Combine directly affected consumer
witnesses into the next coherent cohort instead of launching the same owner suite
after each small edit. Existing families can proceed independently.

Use one native builder and immutable prepared inputs for the candidate.
Execute independent cohorts concurrently only when resources and fixtures permit.
Keep generators in their registered dependency order, once per coherent candidate.
Leave broad regression/platform/browser work to the normal CI policy; do not
trigger CI without publication/dispatch authority.

When current report identities change, include the tracked manual harvest-history
owner in the handoff. Follow the
[CI history contract](../../../../docs/development/ci-pipeline.md): materialize
history explicitly from source-current reports, review the changed unpublished
receipt, run the full history comparison, then refresh downstream scheduler
outputs. The normal scheduler write does not update this ledger. Identical card
support counts do not establish identical architecture or assurance receipts.
Keep the manual policy and historical rows intact. A tracked-only preflight or
an artifact from an earlier source cannot replace the full comparison. Defer all
these commands when the current scope prohibits generation or verification.

A changed input invalidates affected evidence. The test controller derives the
affected rerun set and obtains review for the resulting candidate. Never relabel an
old receipt as evidence for a new commit. Cross-candidate reuse requires the
repository's own unchanged-input mechanism and provenance, not an ad hoc cache.

## Safety checks proved in consolidation

Include these targeted checks whenever a consolidation pass deletes, renames,
merges, or syncs affected surfaces:

- **Re-export safety:** Run an AST `ImportFrom` re-export check before deleting
  imports in `semantic_runtime/*_runtime.py`.
- **Native dynamic lookup safety:** Run a Rust `getattr` string check before
  deleting `quorune/` imports or constants that native code may look up by name.
- **Undefined-name safety:** Run a CPython `symtable` check to catch missing or
  shadowed names after moving helpers or imports.
- **Rollback state safety:** Re-read `session.state` after any rejected
  `session.act()`, because rollback replaces `engine.state`.
- **Capability-shard ownership:** Check `capability-registry-shards/*.json`
  `implementation_components` before renaming or merging
  `quorune/rules/p2_*.py`.
- **TypeScript strip-only syntax:** Keep `node --test` strip-only `.ts`
  extensions intact when syncing `web/`.
- **Rust MSRV:** Keep Rust changes compatible with `rust-version = "1.90"`.

## Close the loop honestly

Retain the full candidate review, original assertions, native dependency discovery
and per-card complete-clause evidence. Report authored, executed, accepted and
published as different states. A source-only handoff includes the intended
cohorts, regeneration obligations and unresolved runtime questions, with zero
executed checks.

For later skill evaluation, compare representative family tasks with the previous
workflow using measured usage, duplicate check requests, iteration latency and
missed obligations. Evaluate scope routing and deliberate refusal of incompatible
variants as well as successful consolidation. Do not infer skill effectiveness
from these instructions or from one source-authored demonstration.
