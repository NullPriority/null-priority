---
title: "Codex project instructions"
status: "current"
authoritative_source: "repository-wide agent boundaries and navigation"
verified: "2026-12-01"
audience: "coding agents"
maintenance: "hand-maintained"
---

# Codex project instructions

Check the actual Git worktree, branch, and relevant CI state. Start with the
[architecture map](ARCHITECTURE.md) and the scoped instructions below. Code,
versioned schemas, executable tests, machine-readable policy, and pinned
snapshots define behavior. Follow the [documentation map](docs/index.md) to
generated evidence for changing measurements.

| Work | Start here |
| --- | --- |
| Rules, compiler, CardPrograms, projections, or replay | [Engine instructions](quorune/AGENTS.md) · [Implement a card](docs/extension/card-implementation.md) |
| Rooms, principals, local server, or persistence adapters | [Server instructions](server/AGENTS.md) · [Server map](server/README.md) |
| Browser UI or headless browser tests | [Browser instructions](web/AGENTS.md) · [Web client map](web/README.md) |
| Python tests or fixtures | [Test instructions](tests/AGENTS.md) |
| Generators, CI, or certification | [Tooling instructions](scripts/AGENTS.md) |
| Documentation or claims | [Documentation instructions](docs/AGENTS.md) |
| Shared work, exact-source finalization, or CI recovery | [Agent development workflow](docs/development/agent-workflow.md) |

## Repository boundaries

- Null Priority is the product, `null-priority` is the repository, and
  `quorune` is the Python namespace. Before changing any compatibility name
  or field, read the [rebrand status](docs/REBRAND_STATUS.md).
- `CommanderEngine` and typed rules owners control gameplay. A player command
  consumes a capability issued to the authenticated principal. Generic effects
  require a scoped arbiter capability. Gameplay, enforcement, CI, and releases
  must run deterministically without a live model. Derive principal identity
  from transport authentication.
- Preserve the pinned rules and card snapshot, protocol versions, exact Game
  Record v3 replay, deterministic hashes, transactional rollback, and
  principal-scoped visibility. Keep network access in managed card-data refresh.
  Unknown semantics and untrusted dependencies
  fail closed before mutation. A yield never suppresses a meaningful action.
  Keep support, trust, composition, and match-readiness claims distinct.
- All visible browsers are user-owned. Require explicit current authorization
  to open, focus, navigate, or reuse one. Run automation headlessly and clean
  up processes it starts.
- Keep credentials, private packets, live records, raw capabilities, and
  downloaded card data out of Git. Use scoped worktree ownership and inspect
  staged paths before committing.

## Local SpannerCG reference

Use one dedicated detached checkout of the open integration pull request's
live head as the sole local Omni index writer. Resolve the PR head branch
and commit from GitHub before each refresh. Verify the fetched pull head
matches that commit and the [repository settings](spannercg.json) match
the intended repo. Never use the PR base, a local setup commit or a dirty
development checkout as the index source. Keep development worktrees read-only
with respect to the graph.

Refresh before graph-dependent work and after new pushes. Serialize updates,
require a clean fast-forward, and stop on divergence, PR closure, a changed
head branch or a nonlocal backend. Reconfirm the source after merge. Run the
[pinned census](docs/development/agent-workflow.md#local-spannercg-census)
for language coverage. Index once, then sync. Verify backend identity, indexed
commit and real symbol and caller queries before recording freshness outside Git.

Compare the indexed revision with the actual task checkout. Inspect local
changes, excluded paths and affected callers directly. If the graph is stale
or unavailable, use source search and the architecture and impact policies.
Graph coverage never establishes branch correctness or verification.

## Local checks

Use a real worktree-local CPython 3.12 `.venv` and the repository's
[worktree readiness command](docs/development/agent-workflow.md#local-environment).
Inspect `scripts/quick_gate.py --dry-run` and run the exact focused checks
it identifies for your change. Ordinary source changes push directly on the
feature branch with a fast safety pre-push hook; generated reports, full corpus
audits, architecture validation, and broad checks run automatically in CI as
described in the [generated reports section](docs/development/ci-pipeline.md#generated-reports).

Use Conventional Commit subjects. Before opening or updating a pull request
or diagnosing CI, follow the [CI pipeline](docs/development/ci-pipeline.md)
and the [agent development workflow](docs/development/agent-workflow.md).
