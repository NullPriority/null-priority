---
title: "Agent project instructions"
status: "current"
authoritative_source: "repository-wide agent boundaries and navigation"
verified: "2026-12-25"
audience: "coding agents"
maintenance: "hand-maintained"
---

# Agent project instructions

Before every Windows application launch, restart or cutover, follow the
[Codex instruction check](docs/operations/local-app.md#codex-deck-and-player-instructions)
in the actual launcher environment. Verify the deck pilot before declaring the
release ready. The optional arena harness has a separate operator procedure.

Check the actual worktree, branch, local edits and relevant CI state. Read
the applicable scoped instructions. Use the [architecture map](ARCHITECTURE.md)
for ownership boundaries. Code,
versioned schemas, executable tests, machine-readable policy, and pinned
snapshots define behavior. Follow the [documentation map](docs/index.md) to
generated evidence for changing measurements.

## Code navigation

For code questions, debugging and change impact, reuse a valid source/index-bound
owner lookup or start with one bounded `spannercg_explore` MCP call when available. Use the [repo ID](spannercg.json)
`NullPriority/null-priority` and the absolute worktree path as `projectPath`
when required. Ask one focused question or group related symbols and a
filename. For a flow, name both endpoints. Start with `maxFiles` of 1–3 and
widen only for a missing dependency. Skip discovery for a known line, literal
lookup, log or configuration value.

Use the returned source, paths, callers and dependents directly. For a named
relationship, confirm that the answer contains the requested owner/caller path;
a symbol count or successful tool response alone does not establish it. Avoid
rereading unchanged code or dumping entire responses, inventories or logs.
Keep only relevant excerpts and file locations. Compare the indexed SHA
with HEAD and check staged, unstaged and untracked files. For changed or
missing code, read the affected local ranges. Use targeted search for dynamic
dispatch, excluded files, fixtures and missing callers. A missing edge never
proves code is unused. If MCP is unavailable, proceed locally.

| Work | Start here |
| --- | --- |
| Rules, compiler, CardPrograms, projections, or replay | [Engine instructions](quorune/AGENTS.md) · [Implement a card](docs/extension/card-implementation.md) |
| Rooms, principals, local server, or persistence adapters | [Server instructions](server/AGENTS.md) · [Server map](server/README.md) |
| Browser UI or headless browser tests | [Browser instructions](web/AGENTS.md) · [Web client map](web/README.md) |
| Python tests or fixtures | [Test instructions](tests/AGENTS.md) |
| Generators, CI, or certification | [Tooling instructions](scripts/AGENTS.md) |
| Documentation or claims | [Documentation instructions](docs/AGENTS.md) |
| Shared work, exact-source finalization, or CI recovery | [Agent development workflow](docs/development/agent-workflow.md) |

## Implementation pattern

For card and rules changes, follow [Implement a card](docs/extension/card-implementation.md).
For campaign work, record the source identity, existing piece/owner, intended
route, exact write claims and required evidence in the bounded assignment.
Apply these implementation principles to every card and rules change:

1. Extend an existing compiler production when the typed runtime already owns
   the behavior. Compose existing pieces when their contracts cover the clause.
2. Create a new typed owner only for a demonstrated missing contract. Record
   why current owners cannot express it; give shared changes one owner before
   dependent consumers expand. Keep reviewed card-specific overrides narrow.
   Do not create wave-, priority-, or numbered helper buckets (such as
   `semantic_runtime_helpers_NN`, `p2_wire_*`, `p2_b*`, or `wNN`); consolidate
   broad switch-heavy functions into established mechanic-named owners and
   retire legacy buckets as families consolidate.
3. Reuse existing fixtures, builders and parameterized witnesses. Do not create
   per-card helper files, wrappers or copied tests merely to separate workers.
4. Preserve every assigned ID, face and material clause. Unknown or unfinished
   behavior remains explicit; a status flag or one working ability cannot close it.
   Every card follows the single neutral route
   `explain -> compile -> audit -> card pieces -> mechanic owner -> verify`
   regardless of provider or queue; `P1`/`P2`/`P3` are strictly work-queue
   metadata, not implementation categories. Face handlers register through the
   single neutral `FaceHandler` route in `quorune/compiler/p2_face_registry.py`
   (the former `card_face_finalization.py` per-card list is retired).

For campaigns, submit exact changed paths/symbols, owner decisions, all card dispositions,
shared registration intent, affected selectors and unresolved obligations.
The hub checks actual writes against claims and runs combined verification;
independent review and the canonical acceptance contract decide completion.
Use the [code-health guide](docs/development/code-health.md) for competing owners,
with a bounded external shortlist rather than a new registry or deletion quota.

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

## Integration checkout and SpannerCG

For card campaigns across any host or provider, start with the
[card factory](.agents/skills/null-priority-card-factory/SKILL.md), then read the
[card throughput skill](.agents/skills/null-priority-card-throughput/SKILL.md)
and the [card family consolidation skill](.agents/skills/null-priority-card-family-consolidation/SKILL.md).
The main chat coordinates. Keep the card-implementation route provider-neutral;
take worker-count and batch-size tuning from the active campaign plan or
generated status rather than hardcoding counts here. Support roles count
separately. Use SpannerCG for ownership and impact, with source/index
identities and local-delta checks.

Resolve the selected delivery branch and its live PR base separately. There
may be at most one active campaign PR; private task branches share it. A
merged PR is historical. With no open PR, preserve the selected source and
prepare locally. The next sole PR requires existing publication authority
and a resolved source/base. Do not automatically merge or substitute the
default branch. The general graph-tracking fallback below is not campaign
authority. A host that does not discover `.agents/skills` must read this same
canonical skill explicitly; do not create another provider-specific copy.

Use one persistent checkout as the local graph writer and consolidation point.
Keep task worktrees separate. The checkout has two modes, detached for tracking
and on a local branch for consolidation. Use the integration controller when
installed. Without it, follow the same checks manually. Never move a checkout
containing local work to make it match a graph or remote.

### Select the source

- Resolve the default branch from live GitHub metadata. Only follow open PRs
  into that branch from this same repository, authored by the repository
  owner or the verified Codex connector bot. Verify repository and author IDs.
  Codex acting under the owner's credentials counts as the owner. Ignore
  forks, labels, names in commit text and branch naming conventions.
- Honor an explicit eligible operator pin and stop on an invalid pin. In
  automatic mode follow the highest-numbered eligible open PR authored by
  the repository owner. With no owner PR follow the default branch.
  Drafts may be indexed. With no eligible PR, track the default branch.
  Re-evaluate after merge or closure, including squash merges. Never push
  consolidation work to the default branch. A task's explicit target governs
  that task and does not implicitly retarget the shared checkout.
- Compare the PR metadata, its pull ref and the actual remote head branch.
  Fetch and verify the exact SHA again before switching. Require a fast-forward
  for the same target. A confirmed change of target may cross histories only
  from a clean detached checkout at the last recorded SHA. Retain a recovery
  ref. Stop on divergence, a renamed head, dirty files, unrecorded commits,
  an unfinished Git operation or unavailable metadata. Never reset or stash
  another task's work.
- On an ancestry refusal after merge or closure, inspect the effective installed
  controller, recorded source, selected target and pin. Use a supported verified
  target-change transition; do not weaken same-target divergence checks.

### Consolidate, publish and cut over

1. Serialize refreshes and take a persistent hold before integrating. Start a
   dedicated local branch at the resolved PR head. Record the PR, remote head
   branch, base SHA, local branch, claims and evidence outside Git. Preserve
   existing source branches. Inventory local-only commits before selecting
   work. Bring in explicitly scoped, reviewed commits by fast-forward or
   cherry-pick. Resolve overlap with the owner. Never sweep in all worktrees.
2. Freeze the exact candidate. Follow the [development workflow](docs/development/agent-workflow.md)
   for environment, impact, tests, generation and independent review. Record
   the commit and tree hashes. A changed input invalidates affected evidence.
   Keep the hold across sessions and failures. Check remote freshness before
   publishing. If the PR moves, preserve the candidate, reconcile on the new
   head and repeat affected checks.
3. Only with publication authorization, push the exact reviewed checkout to
   that PR's head through the normal hooks. No force pushes or automatic merge.
   For asynchronous publication, use a dedicated isolated publisher checkout
   with a pinned candidate SHA and explicit queue states (max 1 in-flight push
   per branch; see [coordination](.agents/skills/null-priority-card-family-consolidation/references/coordination.md#nonblocking-asynchronous-publication-lane)).
   Confirm GitHub's head SHA and CI status separately. Release the hold only
   with a clean, confirmed remote match, then refresh the graph. Retain
   unpublished branches for explicit recovery if the PR closes mid-session.
4. Cutover requires separate authorization. Build from the verified consolidation
   commit, record release and browser identities, preserve the previous release
   and durable store, check backups and probe the candidate. For a server switch,
   confirm the listener, active games, artwork batches, recipe leases and pending
   renders. Completed or failed images with leftover progress rows do not count
   as active. Never clear leases to force a window. Verify health, served asset
   hashes and data continuity after switching. Keep a tested rollback path.
   Publication, CI, deployment and merge are separate outcomes.

### Graph freshness

The watcher updates only the clean detached checkout and local Omni.
During a hold the graph stays at the last verified revision. The controller
verifies the loopback backend, repo ID, indexed commit and sample queries.
The scheduled refresh interval is an attempt cadence, not guaranteed freshness.
Report selected source, checkout/candidate and indexed full SHA separately,
with the last attempt/result, skip reason, successful verification time and actual
index-build time where observed; otherwise record unknown or unavailable.
Source selection or a new verification timestamp alone does not prove that the
graph was rebuilt. Changing `projectPath` does not index that tree. While a
candidate is frozen in the controller checkout, assemble its successor in a
different worktree. Refresh
at clean accepted checkpoints through the controller; local indexing during a
hold requires an explicitly supported checkpoint operation. Keep its indexed
local source identity distinct from the remote publication identity.
Follow the [compiler coverage workflow](docs/development/agent-workflow.md#local-spannercg-census).
Readers must not reindex, change MCP settings or bypass SCIP guards.
Use the impact plan and executable tests for verification.

The controller may warm generated reports after a verified source refresh using
the [generated cache hook](docs/development/agent-workflow.md#periodic-generated-cache-refresh).
Keep its existing writer lock and hold checks active. The hook reuses immutable
owner artifacts shared by linked worktrees; it does not update the graph,
manually maintained history, or acceptance evidence. Ordinary implementation
and consolidation loops request only the reports they need and reuse matching
owner keys. Do not bootstrap the corpus or run complete finalization on every
checkpoint, Markdown edit, or unchanged watcher attempt.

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
