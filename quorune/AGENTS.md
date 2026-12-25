---
title: "Engine instructions"
status: "current"
authoritative_source: "scoped engine contribution and verification policy"
verified: "2026-12-25"
audience: "coding agents"
maintenance: "hand-maintained"
---

# Engine instructions

Read the [architecture portal](../ARCHITECTURE.md), the relevant
[generated status](../docs/index.md#generated-current-status), and the
owning code, schema, and tests. For replay, projection, and trust, start with
[replay](../docs/architecture/replay.md), [visibility](../docs/architecture/visibility.md),
and [trust closure](../docs/architecture/trust-closure.md). Preserve old readers,
deterministic hashes, exact event and action order, capability denial, and
principal-scoped output. Treat CardProgram descriptors as pinned data and route
each mutation through its typed owner.

## Rules and architecture changes

The repository is incrementally extracting coherent rules ownership from the
central engine. Do not perform a big-bang rewrite and do not move code merely to
reduce a line count.

Before editing production behavior, establish the changed family's independent
expected-behavior contract through the
[rules assurance model](../docs/rules/assurance-model.md). Use the pinned rules,
Oracle text, and relevant rulings rather than deriving the expected answer from
the implementation, compiler output, support classification, or replay under
test. The testing strategy owns the applicable semantic distinctions, action-
completeness boundary, and temporal evidence; link to it instead of copying a
family-specific checklist here.

A valid rules family:

- represents a reusable Comprehensive Rules behavior rather than a card name,
  collector number, set code or Oracle ID;
- uses immutable typed queries/proposals/transactions and a narrow mutation
  owner;
- removes the prior implementation and narrows dependency direction;
- lowers source-spanned CardProgram V2 nodes when Oracle text participates;
- declares fine-grained capabilities and ambient interaction dependencies;
- shares legality between offers and command validation;
- fails closed for unsupported variants;
- adds positive, negative, malformed-input, rollback, multiplayer, replay,
  privacy, property and focused mutation evidence where applicable;
- regenerates rules, compiler, card, architecture and status artifacts once at
  the final exact head.

Plan combined card-support work against the active campaign plan and
[generated status](../docs/index.md#generated-current-status) for the pinned
Commander snapshot. Smaller deliveries
and defect fixes run the same applicable CI checks. Keep each mechanic's
contract, ownership, evidence and commits independently reviewable. Count
each Oracle ID once and subtract lost support. Measure whole-card closure
independently from parser matches, ability gains, residual reductions and
forecasts. Continue to prioritize correctness, trust, replay and privacy.

Do not add a second capability, mechanic, compiler, scheduler or runtime
component registry. Do not add runtime Oracle parsing or arbitrary executable
callbacks. Repeated source-pinned descriptors must become a generic compiler
production and component family. Do not create new numbered or wave-scoped
helper buckets (`semantic_runtime_helpers_NN`, `p2_wire_*`, `p2_b*`);
consolidate broad switch-heavy functions into established mechanic-named
owners.

Follow the [dependency rules](../docs/architecture/dependency-rules.md)
and the accepted [ADRs](../docs/adr/index.md). A production module or function over
the policy threshold is measured debt; growth requires the documented review
path. The generated architecture audit is the measurement authority.

When a size check fails, map the responsibilities of the entire module.
Aim for two to four cohesive owners and preserve the public interface.
Check imports and callers, then rerun the affected runtime tests and
architecture checks. Avoid formatting changes that only reduce line counts.
Evaluate changes against the multi-metric ownership scorecard in
[code-health.md](../docs/development/code-health.md#compare-ownership-between-passes)
(competing owners, fan-out, write concentration, lookup hops, and edit sites
per new consumer) rather than line count alone.

Before an ownership extraction, use `simctl architecture changed --base
origin/main`, `simctl architecture show <subsystem>`, and `simctl architecture
debt` to retrieve bounded current context. Use `writes`, `runtime-text`, and
`owners` for exact mutation, raw-text, and live worktree provenance. Do not
infer current branch, certification, or Slot A/Slot B state from generated
prose, and do not hand-edit architecture metrics. A new prohibited runtime
Oracle-text identity, fixed card identity selecting generic behavior,
engine-local direct write, or unowned direct write must fail the architecture
guard; removal is the intended direction. Card identity may remain typed data;
the bounded identity-flow inventory, not lexical collision with a card-name
corpus, determines whether it became implementation authority.
