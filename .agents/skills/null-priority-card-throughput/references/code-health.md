# Code health within a card campaign

Load this reference only for a code-health task or a mechanic with competing
behavior owners. Read the [audit guide](../../../../docs/development/code-health.md)
for commands and output limits. Load [tool choices](code-health-tools.md) only
when choosing or operating a detector. Do not send the detector catalog or
whole reports to every implementation worker.

Use the [family consolidation skill](../../null-priority-card-family-consolidation/SKILL.md)
when the task is to make related cards consume an existing semantic owner. It
adds focused mapping and migration references while reusing this campaign's
operations and acceptance. Explicit standalone consolidation scope takes
precedence over the campaign priority order below.

## Ground the work

Use the existing reusable-rules-piece inventory, architecture policy, change-impact
policy, and current source files. The mapper adds a compact code-health overlay to
its mechanic map: actual files/functions, candidate shared owner, callers,
intentional differences, dependencies, verification selectors and evidence paths.
Do not create a competing permanent card or ownership database. Fingerprint the
source and recheck affected files when the implementation or detector changes.

The bootstrap separates source categories and emits bounded Python body/shape
and static-import candidates. Rust initially receives a file census; inspect
Rust syntax and dependencies with the selected tools. Failed, capped, or absent
analysis is unknown. Large functions, caller fan-out, code similarity and few
visible callers each identify leads, not defects or dead code.

## Select a bounded improvement

Preserve P1 before P2 before P3. Prefer a duplication or ownership correction that
unblocks a queued mechanic or eliminates repeatedly patched behavior. Start with
one owner and one coherent behavior family. Estimate caller migration, test and
integration work before dispatch; keep broad engine rewrites out of the wave.
If the change does not fit the current wave budget, record a separate candidate
and continue other ready packets. Do not stop the campaign for a repository-wide
cleanup or impose a line-removal quota.

Use [the candidate template](../../../../tools/code-health/candidate-template.json)
for the small shortlist. Keep filled records and raw reports in the external
campaign evidence directory. Record literal/structural/semantic evidence separately
and count overlapping candidate lines once. Candidate lines are not removable
lines. A candidate stays a lead until its callers and behavior contract have been
reviewed. An embedding score never authorizes a merge or deletion.

## Establish equivalence and ownership

Compare inputs, defaults, preconditions, errors, all material card clauses,
mutation and event ordering, deterministic randomness/replay, rollback, hidden
information and serialization. Inspect differences in cost payment, target
legality, optional/mandatory actions and intervening conditions. For Python/Rust,
also check integer bounds, conversions, FFI errors and feature-specific behavior.
Preserve an independent oracle or verifier and intentional compatibility adapters.
Choose an existing correct owner before introducing another helper.

Write focused characterization tests with independently justified outcomes for
the risky behavior, plus relevant differential/property tests when useful.
Agreement between two implementations alone is insufficient. Do not demand new
tests for prose-only or trivial reversible edits. Add a durable architecture guard
only when it expresses a reviewed boundary absent from existing guards.

## Dispatch and accept

The coordinator assigns the shared primitive and its contract to one worker;
dependent card workers consume the reviewed interface. Claim the affected
files/symbols and serialize overlapping changes. Require one canary for a new
primitive, then expand its proven family while unrelated packets continue.

The consolidator/test controller uses the normal immutable candidate, focused
checks, independent review and cleanup gates. A refactor must satisfy the same
behavior and source-evidence requirements as card code. Review every migrated
caller, retain meaningful tests, and remove a superseded path only when its known
callers and supported entry points have been accounted for. Dynamic loading and
FFI gaps remain explicit. The test controller cleans owned worktrees after the
accepted integration; follow [operations](operations.md).

Record authored-production lines added/removed, behavior owners removed, affected
callers, new boundary violations, regressions, acceptance latency and usage when
available. Keep refactor metrics separate from unique fully accepted cards/hour.
The desired outcome is less repeated implementation and easier verified changes;
the detector score itself is not an acceptance gate.
