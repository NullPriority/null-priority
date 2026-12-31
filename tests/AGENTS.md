---
title: "Test instructions"
status: "current"
authoritative_source: "scoped test contribution and verification policy"
verified: "2026-12-25"
audience: "coding agents"
maintenance: "hand-maintained"
---

# Test instructions

Use the [testing strategy](../docs/testing/strategy.md),
[rules assurance model](../docs/rules/assurance-model.md), and the
focused local check boundary in the [development workflow](../docs/development/agent-workflow.md#verify-and-finalize).
Keep stable test identities where trust, impact selection, shard ownership,
or conformance evidence names them. Treat historical replay bundles as
immutable compatibility fixtures.

When adding or changing a fixture, manifest entry, registry record, generated
source, schema, workflow input, or package input, identify every consumer before
pushing. Do not assume that Linux, Windows, package, browser, or generated jobs
consume the same source unless the repository proves that they do. Prefer one
canonical manifest or machine-readable source. When duplicated consumer lists
must remain, add or preserve a deterministic completeness check.

The compact CI card database is specifically owned by
`tests/fixtures/compact-ci-fixtures.json`. Linux, Windows, generated, browser,
main-smoke, nightly, quick-gate, and local-gate consumers must call
`scripts/build_test_database.py build-ci --output <path>` and must not copy
`--fixture` arguments. Run `scripts/build_test_database.py validate-ci` after
changing its manifest, builder, or any consumer. That command validates paths
and consumers; shared fixture payloads also have to merge. After adding or changing
fixture payloads, also build the canonical compact database with
`scripts/build_test_database.py build-ci --output local/test-data/ci.sqlite3`;
identical Oracle IDs must retain one consistent record across fixture files.
Focused test-only databases may continue to pass their narrow fixtures directly
to `build_fixture_database`.

Compiler-only tests must construct a minimal `CardRecord` directly instead of
depending on an incidental card in the local or compact CI database. Tests of
generated inventories must compare identities against their authoritative
machine-readable inventory; never pin a volatile queue, capability, contract,
card, or residual total as an independent expected literal. Stable pinned-source
totals are allowed only when the count itself is the contract being tested.

When a compiler composition layer promotes syntax that leaf compilers still
reject in isolation, its source paths must select the affected whole-card and
real-Oracle consumer expectations through
`platform/change-impact-policy.json`. Preserve correct leaf rejection, convert
promoted integration cases to positive witnesses, and use a deliberately
constructed boundary when an exclusion still needs protection. The
[testing strategy](../docs/testing/strategy.md) owns these three test purposes; do
not churn unrelated real cards through a generic "unsupported" slot.

Before freezing a grammar expansion for public CI, run its owning compiler test
class once alongside the focused regression. Check earlier material/residual
expectations as well as the new positive case, and retain a true unsupported
neighbor when a former negative becomes supported. Record the command and
numeric result so those checks can be reused while their source inputs match.
For multi-worker or campaign runs, follow hub-centralized deduplicated
verification in
[verification.md](../.agents/skills/null-priority-card-family-consolidation/references/verification.md):
hand off affected selectors instead of running overlapping suites per worker.
