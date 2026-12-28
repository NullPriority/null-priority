# Combined implementation and testing

| Setting | Default | Effect |
|---|---:|---|
| Authors | 12 | Count actual implementers separately from support. |
| Cards per author handoff | 5 | Keep related behavior and likely writes together. |
| Ready rounds | 2 | Stock 24 packets beyond current work. Refill at 18. |
| Submitted card trigger | 30 | Freeze all compatible submissions at this threshold. |
| Oldest submission | 20 minutes | Flush an incomplete batch to avoid stranding work. |
| Test processes | Start at 8, cap at 12 | Measure capacity separately from agent count. |
| Release review | 500 net new cards or 3 hours | Review at the first limit reached. |
| Free memory reserve | 2 GiB | Apply to both physical and commit headroom after forecasting jobs. |
| Usage stop | Disabled by default | For a limited run, set a percentage and check every active window. |

Use current user settings first. A full 12-author wave can produce 60 cards. A 30-card trigger can pick up 33 assembled cards. Keep the last ready group together.

A team of 16 fits 12 authors, one High test consolidator, one Medium independent verifier, one Medium Rust performance reviewer and one checkpoint specialist. If a scout or shared specialist is needed, count that seat. With fewer agents, reduce author lanes and combine compatible support duties. Never combine authorship with independent approval. When no delegation is authorized, run in stages and leave independent approval pending.

## Operator cycle

Use the selected worktree interpreter. Resolve paths relative to this skill. Store snapshots and reports in private campaign evidence outside Git.

```text
python -B scripts/flow.py settings --config overrides.json
python -B scripts/flow.py pulse observation.json --config overrides.json
python -B scripts/flow.py queue candidates.json
python -B scripts/flow.py verify batch.json
python -B scripts/flow.py review-ready observation.json
python -B scripts/flow.py route observed-results.json
```

Use `verify batch.json --pair-fixtures` for a new plan when long tasks delay early results. After each sealed receipt, use [review-ready](verification-plan.md#review-cards-as-their-evidence-arrives) to hand off finished cards. Preserve the full plan for the final route.

The command reads JSON and prints one proposed decision. It never starts agents, edits the journal or grants acceptance. Use the campaign's existing controller to commit decisions and reconcile host receipts. For a new run choose the workflow in [flow.json](../flow.json). Apply partial overrides without editing the repository. For example `{"team":{"authors":8},"queue":{"packet_size":4},"checkpoint":{"elapsed_hours":2}}`.

A pulse takes the following observation using real full commit and tree values. Fill candidates per [queue.md](queue.md). Derive the named sets from the authenticated ledger.

```json
{
  "head":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "tree":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "mode":"run", "team_limit":16, "other_children":0, "available_author_starts":12,
  "remaining_percent":[72,44], "accepted":[], "held":[], "submitted":[],
  "oldest_submission_seconds":0, "checkpoint":{"accepted":[],"elapsed_hours":0},
  "busy":[], "testing":false, "publishing":false,
  "repair_ready":false, "source_exhausted":false, "dependency_blocked":false,
  "candidates":[]
}
```

Use `other_children` for extra seats outside the standard role list. Reduce `available_author_starts` by the measured budget. A worker is busy until its submission or stop is acknowledged. Bind active packets with owner, oracle_ids and write_paths. Keep pending approvals and held cards out of circulation. Use `drain` to accept no new work and finish every in-scope submission, including fresh repair attempts. Use `pause` to preserve outstanding work and exit safely. Usage windows are percentages **remaining**. A missing required observation prevents admission until rechecked.

## Pull and hand off

1. Before the first pull, rank known demand and fill the ready buffer. Do not wait for the entire queue to be classified before starting a qualified packet. Preserve all prior accepted and held IDs. A precon is a planning group. If it has 17 suitable missing cards, propose 5, 5, 5 and 2. Split parallel ownership only when writes can be isolated.
2. Offer the first ready compatible packet in priority order. The coordinator or the existing atomic claim path compares the observed journal revision under lock, rechecks all IDs and predicted write paths, commits the actual handoff and returns one lease. If someone wins the race, rebuild from live observations and pull again. Never maintain a second queue of fictitious reservations. A blocked packet holds its place and dependency reason.
3. Authors own only their granted paths. Include ordinary implementation, positive and negative tests, a diff self-review, assumptions and the shared edit request. Send the tested-state field as pending. No local execution, compilation or build by an author. Use submission receipts to associate a person, base, patch digest, changed files, oracle IDs and frozen checklists. Preserve the exact submitted revision before lifting a lock.
4. The consolidator checks the actual diff and tests, owns collisions and shared files and adds missing witnesses. Batch by distinct submitted identities. Freeze once. The next accepted handoffs can accumulate in a separate queue while the current source is immutable. Do not require every author to finish before starting the first eligible test batch.
5. The test lead runs [one disjoint plan](verification-plan.md) across all cards at that revision. Each catalog is a distinct input. Share one prepared native artifact and fresh catalog per matching source. Check exact discovery and dependency inputs once before starting the pool. Avoid a separate full compile per card. Mark the source, attempt, selectors, expected subcases, dependencies and worker receipts immutable.
6. Group failures by responsible file or shared cause. Retain the test ID, subcase, catalog, first failure, expected and actual behavior, evidence hash, all affected IDs, owner and revision. A missing result is pending. Replay failures first, then missing work, then required dependent checks. Never silently reclassify a pass on another revision. Admit unaffected historical results only where the acceptance contract explicitly permits the exact content match.
7. Return the consolidated revision with each repair. The author first checks local status and unfinished operations. Preserve unacknowledged work on a private branch or in a recorded patch and stop on foreign edits. If the submitted tip is an ancestor, fast-forward under the repository mutex. If the consolidator integrated the delta as another commit, start a clean repair branch from the supplied SHA and keep the submitted branch intact. Reapply only unsubmitted work with explicit ownership. Never reset the live branch, reuse stale fixtures or cherry-pick the already integrated patch. Self-review and hand back only the correction.
8. The verifier independently checks complete integrated behavior, including regression loss. Report net unique accepts and completion-equivalents separately. Save the journal cursor, pending and blocked lists, accepted set, last performance review, test and publication receipts and last checkpoint. Reattach to existing work after interruption.

## Throughput measurements

Schedule the first pool at eight total workers when headroom allows, shared between catalogs. Compare 4, 8, 10 and 12 on similar workloads. Respect real slot availability, CPU, disk, peak private commit, available physical memory and startup costs for the entire pool. Do not double-count shared pages. Logical CPU count is only an upper bound. Count compiler and browser child processes in the same resource plan. A pool owns each worker slot, never a single token for an unbounded nested pool. Recheck pressure at task boundaries and keep durable per-task results. On transient pressure, stop new starts and let safe running work finish or checkpoint. Resume when measured headroom returns. Do not kill user applications.

For development use the installed test runner and measured grouping. If available, use a bounded xdist pool with loadfile for module fixtures or loadscope for class isolation. Never put a second xdist pool inside each worker. Compare collection with the authoritative roster including nested cases. Scope testmon history to the checkout, environment, Python, dependency set and catalog. Invalidate for native changes, registry, data, dynamically loaded rules and fixture changes. Preserve complete integrated gate coverage.

One controlled 39-file sample with four workers measured 57.59 seconds in plain xdist, 84.28 to seed testmon, 45.34 unchanged and 66.84 after a change, compared to 59.42 for plain xdist after the change. The three seeded failures and two existing failures were detected. Treat it as one observation. Prefer plain xdist on this workload unless a new comparison wins on repeated repair loops.

## Roles outside the author loop

The [performance reviewer](rust-performance.md) receives a read-only commit interval and matching timings. Route any Rust patch through the same writer, coverage review, native checks and repair cycle. Wait for a stable checkpoint before adopting an optimization. Evaluate total time including rebuild, test, integration, dispatch, queueing and repairs.

The CI specialist reviews a checkpoint at the earlier of the configured elapsed time or net newly accepted identities. Export a candidate with exactly approved product changes and prerequisites. Verify the source, baseline and holds, prioritize failed CI checks and hand repairs back. Preserve CI history. A green local gate does not confer release authority. Follow the operator's explicit order for publishing or cutting over. Use the exact reviewed SHA throughout. Record each confirmed boundary. Keep new work outside an active release.
