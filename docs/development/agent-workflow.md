---
title: "Agent development workflow"
status: "current"
authoritative_source: "agent worktree, generated-output, and CI operating policy"
verified: "2026-12-01"
audience: "coding agents and maintainers"
maintenance: "hand-maintained"
---

# Agent development workflow

Use the [repository instructions](../../AGENTS.md) for the global boundaries.
This page owns the detailed worktree, finalization, publication, and CI recovery
workflow. The [contributor contract](../../CONTRIBUTING.md) and
[CI pipeline](ci-pipeline.md) cover human onboarding and workflow implementation.

## Local environment

Use the worktree-local CPython 3.12 environment, never a global `python` alias.
Each worktree's `.venv` must be a real directory created in that worktree;
never symlink or junction it to another checkout's environment. When reusing a
canonical checkout's pinned database, select that file with `--db` or
`MTG_CARD_DB` instead of linking either `data` or `.venv`.
Keep one substantive branch under certification and at most one independent
next-batch worktree. Do not mix their changes.

## Local SpannerCG census

Run this optional command from the repository root with Node.js 22.16+
on the 22.x line or Node.js 24+ and npm. The first run downloads the
[SpannerCG CLI](https://github.com/cloudspannerecosystem/spannercg) from npm.

~~~powershell
npx --yes @google-cloud/spannercg@0.1.19 census .
~~~

The census reports indexable files by language and directory. The
[repository settings](../../spannercg.json) identify this checkout across
worktrees and exclude generated browser types and test fixture data.
Tests and production code remain in scope. The CLI may report that no
backend is configured. The census runs locally without provisioning an
instance, uploading source, or creating a searchable graph.

For an optional local graph, configure the pinned CLI with a loopback Spanner
Omni backend. Verify its endpoint and repository ID before indexing. Use
`index` for initial creation and `sync` for updates. Supply matching SCIP
artifacts for compiler-backed indexes and keep the compiler coverage guard
enabled. Regenerate compiler inputs when the source changes. Record the full
indexed SHA from `status --repo NullPriority/null-priority --json` and check
symbol and caller retrieval against that revision. Keep the database, machine
configuration and exports outside tracked source. Compiler overlays change the
reference population, so validate actual callers before comparing percentages.

## Periodic generated cache refresh

The graph index and generated card reports are separate products. Keep generated
reports available in the persistent integration checkout, with immutable owner
artifacts under `generated-owner-cache` in the repository's Git common directory.
Linked worktrees reuse those keys while keeping their own materialized outputs,
environments and receipts. Separate clones have separate stores. Existing valid
keys under a checkout's `local/generated-owner-cache` are promoted on demand.

The installed integration controller may call this hook after it has verified
and selected a clean detached source. It must retain its existing writer lock
and skip the call while a consolidation hold is active. Pass the controller's
verified full SHA, not a fresh `git rev-parse` used to hide selection drift:

```powershell
.\.venv\Scripts\python.exe scripts\refresh_generated_cache.py `
  --expected-head <controller-verified-full-sha> `
  --db "C:\path\to\the\pinned\scryfall-current.sqlite3" `
  --owner compact-ci-card-dependencies
```

The selected compact owner brings in its declared prerequisite closure,
including the corpus, frontier, reusable pieces and architecture evidence.
It does not select cohort measurements or the manual harvest ledger. Request
`--owner work-selection-cohort-measurements` as well only when that measurement
is needed. Omitting `--owner` selects every reusable owner, not every manifest
owner. Neither mode writes manual history or certifies a candidate.

On an unchanged source, the hook validates the pinned database and matches
the prior selected output hashes and complete cache payloads. It then returns
`unchanged` without running any owner. A new source or missing output enters
the same owner runner used by local finalization and CI. Only missing input
keys generate work; valid keys restore their outputs. An owner is the smallest
rebuild unit. A shared compiler contract change can still require one complete
corpus pass. A warm compiler key without a matching frontier key may require
a separate frontier build; a cold compiler run supplies both products once.

Each completed owner publishes an atomic reusable key, so interruption or a
later owner failure retains completed work. `--max-seconds` is an optional
budget checked between owners, not a hard writer timeout. `--max-owners`
limits newly generated artifact owners; prerequisite checks and cache hits
do not consume it. The next attempt resumes through completed keys. There is
no fixed consolidation duration or requirement to keep working until a timer
expires. The controller's interval is only an attempt cadence.

Exit 0 means warmed or unchanged. Exit 2 means deferred or incomplete, including
a busy lease, checkout edits, a branch checkout, source movement, a budget
boundary, or owner-level failures collected by warming. Exit 1 is a top-level
configuration or validation failure. Keep the structured
result and per-owner timing, hit/miss reason and deferral diagnostics in existing
controller logs. `--result-file local/generated-cache-refresh/last-result.json`
atomically writes the structured outcome separately from process logs; the
destination must remain within this worktree's non-redirected `local/` directory.
Do not delete or rewrite a corrupt immutable key to make the
refresh appear successful. Diagnose it explicitly. A crashed producer can leave
a lease; confirm its writer has stopped before explicit operator recovery, and
never clear leases solely because of age.

The hook does not install a scheduled task, fetch or switch Git, refresh SCIP,
index SpannerCG, acquire the controller's hold, or publish changes. Wire it into
the existing controller; do not create a competing refresh loop. Its operational
checkpoint is not a finalization receipt. Keep selected source, indexed source,
generated-owner state and CI acceptance visible as separate identities.

## Shared development and scope

When the user authorizes two developers, both share the development checkout
and its checked-out branch. Each owns a complete mechanic family and explicit
whole-file claims, including new source, tests and fixtures. Use the local
coordination helper under `shared-development` in the absolute Git common
directory, resolved with `git rev-parse --path-format=absolute --git-common-dir`.
Acquire claims and write transactions atomically; never steal old claims by age.
Prepare central-file integrations first, then claim, reread, apply, validate and
commit them before release. Dirty ownership requires an explicit transfer.
Every index/HEAD mutation uses the shared Git transaction mutex, explicit owned
paths and staged-diff inspection. Unexpected staged content must be reconciled.

Shared checkout-wide mutations and global writers require a freeze request and
explicit idle acknowledgments from affected developers, including confirmation
that no mutating subprocess remains. Either developer holding the output and
integration claims may run a narrow development refresh through its existing
writer with relevant inputs protected for the whole operation. Public candidate
ownership does not reserve development registries, declarations, fixture
manifests or evidence indexes during certification. Commit and release central
integration claims at bounded handoffs. Keep registry, declaration and generated
evidence changes in one write transaction through the paired refresh, preventing
readers from observing an intermediate state. Refresh related declarations and
evidence together, complete cheap structural and whole-card admission checks, then commit
a coherent private checkpoint and release the central claims. Record remaining
native, interaction, replay, rollback and mutation checks as pending and finish
them after that handoff. A private checkpoint does not make a family ready.
Protect all discovered tests only for checks that inspect them; ordinary native
read windows leave the other developer's tests and fixtures writable.
Use isolated logs, temporary databases
and ports; the pinned corpus stays read-only. Live-tree results are development
feedback unless their relevant inputs remained protected for the whole run.
The publisher remains a card developer and alone controls public refs, full
generation, certification and protected merges. Use the other existing checkout
for a frozen publisher-controlled candidate ref, never the shared development
branch itself. Both developers resume in the shared tree during certification.
Record the release cut point and preserve post-cut work when reconciling a
squash merge onto verified main. Use 500 net closed cards as a combined-batch planning target.

Target retained capability-closed cards per elapsed day and active development
hour. Aim for approximately 80% of active effort on reusable card/effect
implementation and focused behavioral evidence, and 20% on independent defects,
publication, coordination and measured delivery improvements. Use available
defect capacity for cards when no ready defect work exists. Verified correctness,
privacy, security and replay failures take priority over this allocation; do not
infer effort percentages or active hours without supporting session data.

Publish according to readiness and risk. Correct defects introduced or exposed
by a family before publishing it. Consolidate independent defects when warranted
without holding unrelated card production. Use the combined 500-card target to
plan card-support work. Certification checks source and behavior at any batch size.

Both developers continually select and complete eligible families, keeping one
active family each and identifying an independent next candidate. Complete the
focused implementation and evidence, commit owned changes, release completed
claims and begin the next family without waiting for reassignment. A family
awaiting shared integration, evidence-index refresh, generation, certification or
merge is pending integration: preserve its checkpoint, record the precise
remaining obligation, release claims no longer needed and immediately select
independent work. Behavioral evidence remains pending until it actually passes;
declaration validation does not replace native tests.

The publisher checks asynchronous candidate results briefly at useful work
boundaries and repairs actionable failures with scoped changes. Never hold the
Git mutex or central-file claims throughout pipeline execution. Preserve post-cut
work when propagating fixes and reconciling verified main. Neither developer
independently switches, resets or rebases the shared checkout; the publisher
coordinates history changes through an acknowledged freeze. Use the existing
durable handoff record for current family, latest private commit, completed
families, pending evidence, measured gains, exact blocker and next action. Label
unmeasured gains and unknown effort; do not run a census for a status update.

Keep the filesystem equally bounded. Use one canonical checkout and keep one
additional worktree only while Slot B is active. Example paths are
`C:\Code Projects\NullPriority` and `C:\Code Projects\NullPriority-<batch>`.
Before creating that second worktree, remove any stale registered worktree
after verifying it is clean and contains no unpublished work. As soon as a
branch merges or is abandoned, remove its checkout with `git worktree remove`,
run `git worktree prune`, and retain the branch itself only when it still
protects unique work. Never leave
one top-level project directory per historical pull request.

## Enter a worktree

After creating or entering a worktree, run its repository-owned readiness
command. `--install-hook` may update only this repository's local Git hook
configuration and refuses to replace a foreign hook policy:

```powershell
.\.venv\Scripts\python.exe scripts\worktree_bootstrap.py --install-hook
```

The command verifies the exact CPython runtime, tracked pre-push hook, primary
test-shard ownership, and the pinned card database selected by `--db`,
`MTG_CARD_DB`, or `data/scryfall-current.sqlite3`, in that order. It compares
database metadata with the tracked compiler-corpus snapshot, reports missing,
stale, and invalid databases separately, and prints the exact standard and
database-backed finalizer arguments for the detected environment. Run it
without `--install-hook` for a read-only recheck. A compact test database is
not a substitute for the pinned corpus database.

## Check upstream data before updating

Use the installed development environment at the repository root. Check the
staging cache without downloading bulk data or writing files.

```powershell
.\.venv\Scripts\python.exe -m scripts.update_sources --check
```

Exit 0 means the selected staged files match upstream metadata and local
digests. Exit 1 means an update is available or staged data is missing or
damaged. Exit 2 means discovery or staging failed. To fetch changes, run

```powershell
.\.venv\Scripts\python.exe -m scripts.update_sources --update
```

Both commands accept `--printings` for the much larger All Cards export
and `--directory PATH` for a dedicated cache. The default is ignored
`local/source-updates/`. Check its `current.json` for paths relative to the
cache, digests, effective date and added, removed and changed rule IDs.
The report distinguishes pending cache work from approved snapshot drift.

The checker compares Scryfall Oracle and rulings URLs and timezone-aware
timestamps. It checks the official Wizards TXT link and available HTTP
validators. Changed archives rebuild staged SQLite from one discovery
response. Unchanged inputs are reused. A rules-only update leaves the
database alone. A successful batch switches the receipt after validation
and retains earlier content-addressed files. Keep the cache local.

The updater does not change running games, the configured card database,
tracked manifests, rule reviews or evidence. A new release needs a separate
pin migration and review of affected citations before certification.


## Verify and finalize

Ordinary source changes go straight through the normal branch and pull-request
pipeline without a separate generation branch, manual workflow dispatch,
downloaded bundle installation, or local finalization receipt. The tracked
`.githooks/pre-push` hook verifies outgoing refs and runs the fast tracked-file
safety scan (`scripts/validate_repository.py --fast-push`). See
[Generated reports](ci-pipeline.md#generated-reports) for the tracked versus
artifact-delivered split and on-demand local reconstruction.

As the default development policy, do not run broad behavioral suites, broad
gates, or historical regression journeys locally. During implementation, run
the exact new behavioral tests and the smallest directly affected owner or
interaction tests that cover the changed contract, together with changed-module
compilation, JSON/schema parsing, applicable deterministic generators and
freshness checks, and diff hygiene. Keep that focused behavioral set within a
small time budget; if the impact plan identifies a broader package, operating-
system, browser, or regression set, leave that set to public CI. Push the
coherent head so public CI runs the remaining affected regressions, replay and
privacy shards, the broad suite, packaging, and headless browser certification.
This is a limit on local test breadth, not a prohibition on behavioral tests;
new behavior requires its exact executable witnesses before the first cloud
checkpoint.
Inspect the deterministic impact plan without executing the broad gate:

```powershell
.\.venv\Scripts\python.exe scripts\quick_gate.py --dry-run
```

The dry-run output is a required change-impact inventory, not proof that the
identified work ran. Its generated-output obligations are satisfied by required
CI or by explicit local finalization when a task needs that evidence locally.
Do not turn the inventory into a mandatory repeated local corpus run. After
source, tests and documentation form a coherent worktree, use the normal PR
pipeline for the remaining generated and acceptance checks.

When a user-authorized focused check covers a semantic-handler or runtime-
component registration change, include
`CardProgramTrustTests.test_global_handler_and_component_inventory_is_capability_bound`
in that focused set. Family-level registration evidence does not replace the
global inventory ratchet.

For a database-backed change, push directly on the feature branch. Pull-request
CI automatically generates, validates, and publishes the immutable
`generated-reports-<sha>` bundle and updates the tracked-output checks without
requiring a separate generation branch, `QUORUNE_CLOUD_SOURCE_CHECKPOINT_REASON`,
manual bundle download, or a second commit. If you want to inspect derived
reports locally before pushing, use `scripts/finalize_generated.py --warm-cache
--owner <id> --db <path>` to populate selected ignored reports and reuse completed
keys. This mode checks tracked prerequisites without changing them. Run
`--write` only for explicit complete local finalization, or install a matching
`generated-reports-<sha>` bundle from CI through its verified installer.

Owner artifacts are keyed by declared content inputs rather than commit SHA,
so a content-identical merge commit reuses the PR census and downstream work.
Operational owner receipts live under `local/cloud-receipts/` so they never
contaminate semantic cache keys, and compiled native binaries (`*.pyd`, `*.so`,
`*.dylib`) are excluded from owner source globs. Generated-owner planning
excludes cache-identity implementation files from semantic affected-owner
selection. An output-triggered validation owner fans out to semantic dependents
when its committed output changes.
`main` pushes publish the exact-main `generated-reports-<sha>` bundle without
write permissions while verifying all tracked runtime/pinned outputs stay
byte-identical. Use manual `workflow_dispatch` only for recovery or diagnosis.

Complete `--write` or `--assemble` finalization runs
`scripts/validate_architecture.py --check` after generation or assembly,
so reviewed operation inventories, architecture exceptions, direct-write
ratchets, and module boundaries remain enforced. `scripts/finalize_generated.py
--check --tracked-only` verifies only committed runtime/pinned outputs on a
clean source checkout.

For explicit local finalization of compiler, capability, CardProgram, or
card-support changes, supply the pinned database. Otherwise, required CI supplies
the generated evidence through the cloud route above:

```powershell
.\.venv\Scripts\python.exe scripts\finalize_generated.py --write --db data\scryfall-current.sqlite3
```

`platform/generated-artifacts.json` owns the complete tracked generated-artifact
inventory, deterministic report commands, write policies, and dependency order.
Reusable owners also declare their direct input groups, implementation entry
points, execution class, database identity, and cache policy. Treat these as
correctness boundaries: update an owner declaration whenever its generator
starts reading another source or helper.
Its discovery policy recognizes the repository's generated path conventions,
generated-document metadata, pinned rules indexes, and embedded third-party
generator markers. Validation fails when a discovered artifact has no owner,
an output has two owners, an output escapes the repository, or a registered
output is absent, untracked, or lacks an independent discovery signal. Pinned
rules snapshots, browser protocol bindings, durable
baseline history, and the protocol demo retain their specialized/manual
generation workflows, but they still have exactly one manifest owner. Do not
hand-order individual platform-status, architecture-audit, or coverage writers,
and do not add a tracked generated artifact without registering its owner.
The registered `rules-derived` owner rebuilds conformance cases, the rules
manifest hashes, the mechanic registry, and their coverage documents whenever
an authoritative conformance review or mechanic contract changes. Do not run
`simctl rules sync`, hand-edit those outputs, or wait for `rules verify` in CI
to discover that drift; the ordinary finalizer command owns it.
`--write` repeats changed owners and their downstream automatic/derived writers
until a pass changes nothing, then runs every freshness check, documentation
validation, and diff hygiene. Database-backed corpus writers use `--db <path>`
or `MTG_CARD_DB`; omitting the database does not refresh those reports. Explicit
local finalization receipts bind the source, generated outputs and selected
database identity. They can avoid redundant local finalization, but the fast
pre-push hook does not require or validate them. Ordinary source pushes use the
normal PR pipeline described above; CI owns required generation and source
validation. Manual performance baselines are never rewritten implicitly.

When explicit local finalization is required for the task, inspect its changed
tracked outputs and stage them with the authoritative source. Do not hand-order
platform status, architecture audit and reusable-piece fingerprint writers.
Ordinary source publication does not require this local corpus pass. Use
`--check` for read-only diagnosis; do not run it immediately after a successful
`--write` on unchanged inputs.

If a database-backed finalizer run reaches a later owner and fails, fix the
source error first. When that correction cannot affect earlier owners, resume
through the same canonical coordinator instead of rerunning the expensive
upstream corpus or hand-ordering generators:

```powershell
.\.venv\Scripts\python.exe scripts\finalize_generated.py --write `
  --db data\scryfall-current.sqlite3 --resume-from <generator-id>
```

Resume mode runs the named manifest owner and every descendant, then still
runs all registered freshness, architecture, documentation, and diff checks.
An explicit first finalization runs the complete manifest. A current receipt skips only that redundant local
rerun; it is bound to the tracked source tree, every registered output, the
manifest discovery check, and the selected database file identity.
Add new source, test, and documentation files to the Git index before this
final run so the receipt fingerprints the files intended for the final commit.

The worktree readiness command installs the repository-owned pre-push hook.
The lower-level hook-only command remains available for repair:

```powershell
.\.venv\Scripts\python.exe scripts\install_dev_hooks.py
```

The hook checks outgoing ref alignment and runs the fast tracked-file safety
scan (`scripts/validate_repository.py --fast-push`). It never runs generated
writers, full corpus censuses, broad tests, or finalization receipt checks.
Hooks are advisory, so public exact-head CI remains mandatory. Also
execute every other applicable
non-behavioral command identified by the plan, including changed-module
compilation, JSON/schema parsing, architecture or repository validators, and
diff hygiene. Resolve every omission before pushing the coherent head.

This authorizes only the exact new tests and smallest directly affected owner or
interaction witnesses before the first cloud checkpoint. It does not authorize
broad gates, historical regression journeys, package or operating-system
matrices, or browser certification. Those remain public exact-head CI
responsibilities except under the diagnostic and release-critical exceptions
below.

## Publication and public CI

Push the coherent exact head and let public pull-request CI run the fail-closed
impact-selected Python, generated, package, platform and headless-browser
checks. Changes to selection, certification, test inventory, generated
ownership, broad state, replay, privacy, protocol or unknown paths retain the
complete pre-merge gate. The exact-main broad workflow executes the complete
cross-platform inventory after every merge without cancelling an older merge
SHA. Use that CI window for independent Slot B work instead of repeating the
same suite locally. Every commit subject and pull-request title must use the
Conventional Commit form `<type>: <imperative subject>`, for example `fix: preserve replay
ordering`; choose the type that describes the durable outcome. Complete
`.github/pull_request_template.md` before opening the pull request. Fill in the
summary, verification, and documentation sections. Link changed documentation
or explain why the existing guidance covers the change. Mention generated
outputs when relevant, and describe compatibility and rollback when the change
affects stored data, authority, or deployments. The exact source head and
generated base/head evidence appear in the `PR / Plan` summary. A broad local
success claim needs the exact command and numeric result. A broad CI claim
needs the authoritative GitHub Actions run URL. `PR / Plan` enforces source-event policy
on open, synchronize, and reopen. The separate `PR metadata / Plan` workflow
validates edits without creating a newer `PR / Certification` check. Moving a
draft to ready for review starts no workflow and preserves the exact-head checks
already produced for that unchanged pull request. Description edits never
launch, replace, cancel, or wait for a regression matrix. Update the description
when its scope, verification, documentation, or rollback guidance changes. The source event derives
its own exact base/head evidence from the immutable GitHub event.

Public CI has a 20-job concurrency envelope. `scripts/ci_plan.py`,
`scripts/nightly_ci.py`, and `scripts/main_broad_ci.py` derive matrix caps
directly from their workflow job graphs so hardcoded counts cannot drift.
`PR` reserves at least one slot for recovery, launches `PR / Generated and
architecture` immediately after `PR / Plan` alongside tests, packages, and
browser jobs, and shares one pre-built compact card database artifact across
consumers. `Main broad regression` reserves two slots and shares one compact
database artifact on misses. `Nightly assurance` runs `properties` with
`max-parallel: 1` (9 non-Python slots derived from `nightly.yml`), allowing 9
concurrent Python shard jobs (18 peak, 2 headroom) while sharing one pre-built
compact database artifact across shards and analysis jobs. Do not add or widen a
matrix without passing the corresponding checked concurrency budget. Ordinary
pull requests partition only the impact-selected module set by its existing
primary owners and add the compact `merge-core` overlay; high-risk changes
retain every primary module. Functional shards use four-process pytest-xdist
execution with `loadfile` scheduling and exact unittest collection parity;
generated-governance remains on the sequential unittest runner with per-module
timing telemetry.

A successful `PR / Certification` publishes the ephemeral exact-head
receipt; Main smoke validates the squash-merged source tree against that
receipt. Never put PR numbers, branch names, exact heads, merge SHAs or workflow
run IDs into `platform/readiness-source.json` or
`platform/architecture-audit-source.json`. PR CI compares those durable sources
with the base revision and rejects newly written volatile provenance; the
historical CI escape ledger remains the explicit owner for observed workflow
incidents. Never create a follow-up commit solely to reconcile squash-merge
identity. Metrics run through a separate nonblocking completed-workflow
observer and never delay or invalidate the receipt. Cross-run reports
distinguish first eligible-head success from eventual final-head success,
publish observation windows and denominators, and keep unavailable values null;
GitHub timestamps must not be presented as active development hours. Main smoke
then runs only the merge-specific receipt/fingerprint check and compact
deterministic replay/server integration. `Main / Broad regression` preserves
the complete Ubuntu, Windows, package, generated, interaction and browser
inventory for every exact main SHA. A completed red broad run blocks later
automatic merges;
`main-red-recovery` may narrow only a provenance-verified nonsemantic Python
fixture or browser test-driver repair, while `main-red-fix-forward` admits an
exact-failed-base PR only through the complete high-risk gate. Neither label
changes gameplay or compiler risk classification. A
broader local behavioral gate is exceptional: use it only when the
user asks or when diagnosing a specific CI-only or release-critical failure
that cannot be isolated from the Actions evidence. The required exact new and
directly affected tests remain the normal pre-cloud evidence; any exceptional
diagnostic must still run only the directly relevant test. Browser automation
remains headless. The complete workflow and recovery commands are in
[CI pipeline](ci-pipeline.md).

Never stage `run/`, `local/`, SQLite databases, Scryfall archives, image or deck
caches, raw capabilities, private packets, provider memory or live Game Records.
Use temporary directories and sanitized recipes for regression records.

## CI failure triage and recurrence prevention

When public pull-request CI fails, inspect every failed job for the same exact
head and available output from started canceled jobs before changing the branch.
Distinguish jobs that never ran from interrupted execution. For each actionable
failure, identify:

- the failed step;
- the exact command;
- the first actionable error;
- the source or tracked artifact involved.

Group failed jobs by shared root cause. Do not assume that every red job is an
independent defect. One omitted generator, stale artifact, missing fixture or
registry consumer, schema change, package input, or documentation update may
surface in several jobs.

Classify each root cause as one of:

- semantic or rules correctness;
- stale behavioral expectation;
- incomplete affected-test selection;
- omitted deterministic repository command;
- stale generated or status artifact;
- cache-input or generated-owner dependency omission;
- missing documentation update;
- missing fixture, manifest, registry, or consumer update;
- package, platform, server, protocol, or browser integration;
- demonstrated transient infrastructure failure.

For a deterministic omission:

1. Use the Actions evidence to identify the authoritative source and every
   affected consumer.
2. Fix every manifestation of the shared cause in one coherent branch
   correction. Do not patch only the first failed job.
3. Run only the directly relevant local diagnostic permitted by the development
   policy above.
4. Rerun applicable compilation, parsing and the focused failing contract.
   Warm only impact-selected generated owners when their reports are needed
   locally. Complete local `finalize_generated.py --write` is for explicit
   local certification; required CI handles the remaining acceptance checks.
5. When the dry-run impact map or an existing validator reasonably should have
   identified the obligation, update that map or validator in the same branch.
6. When duplicated lists, copied workflow arguments, or independently maintained
   registrations caused the omission, replace them with one canonical source or
   add a deterministic completeness validator.
7. Push one corrected exact head, then return to independent next-batch work
   while public CI reruns.

Do not blindly rerun a deterministic failure against an unchanged head. A rerun
without a source change is appropriate only for a demonstrated transient
infrastructure failure.

Do not add a prose-only checklist item when the repository can mechanically
derive, validate, or centralize the obligation. Do not weaken or bypass a real
check merely because the immediate implementation appears correct.

The `main-red-recovery` label requests a machine recovery audit; it does not
authorize focused CI by itself. The audit binds the latest failed main source
tree, exact run and failed job IDs, and either schema-v3 Ubuntu Python shard
results or exact-source Playwright JSON. Python recovery remains confined to
reported failing modules with unchanged decorators and assertions. Browser
recovery remains confined to the reported spec or a stack-named test-support
harness, preserves every test body, tag, and assertion, and may append only the
matching immutable CI-escape record plus affected-owner outputs. Missing,
ambiguous, gameplay, compiler, protocol, product-browser, assertion-changing,
or recovery-authority changes are rejected. `main-red-fix-forward` separately
binds the PR base to the failed main SHA and forces the complete high-risk gate;
it never produces a focused recovery profile.

Selection-authority changes remain high risk except when the base revision's
sentinel proves a structural monotonic addition to
`platform/change-impact-policy.json` or `platform/test-shards.json`. Existing
rules, assignments, overlays, workflows, planners, sentinels, and certifiers
cannot be removed, moved, or weakened through that exception. High-risk PR
receipts bind source and generated-output content and carry a `complete`
profile. A content-identical squash merge reuses that one complete matrix;
missing, stale, mismatched, or non-complete evidence makes main run the full
matrix. Optional metrics and browser-report publication never participate in
semantic certification, while required shard results, generated bundles, and
receipts fail closed when absent.
