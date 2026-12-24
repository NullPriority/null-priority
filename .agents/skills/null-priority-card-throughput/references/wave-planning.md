# Ownership-first wave planning

Mapper, coordinator and hub load this reference for wave mapping, dispatch and assembly. [Operations](operations.md) controls execution and delivery; [campaign state](campaign-state.md) controls sealed records; [acceptance](acceptance.md) controls verdicts. These rules apply across Codex, Gemini and Claude. Preparation authorizes planning and synthetic infrastructure checks, not card implementation, application imports, gameplay tests or index refreshes.

## Wave size and priority

Target **12 implementation assignments of approximately 30 cards**, forming a roughly **360-card wave**. Use smaller separate batches for uncertain foundations, broad changes or repairs. Predicted write ownership determines safe grouping. Do not force twelve equal partitions through a shared file.

Seal the full wave roster and batch membership before dispatch. Pending, blocked, interrupted and failed IDs remain in that roster. A revision preserves its predecessor, reason and authority; removing scope never counts as implementation. Map enough ready candidates and dependency alternatives to fill the intended wave without abandoning higher-priority work. Pause mapping when the ready-wave watermark is full; resume on replenishment, dependency changes or failures instead of spending model turns polling an unchanged map.

Preserve P1 imported/saved-deck gaps, then P2 Commander precons newest first, then P3 remaining legal gaps. Prerequisites inherit their consumers' priority. Record why outstanding higher-tier work is non-actionable before dispatching lower-tier work. Ownership convenience does not reorder the authoritative queue.

At a sustained campaign rate of 40 net newly accepted IDs/hour, 360 IDs represent **360 / 40 = 9 hours** of throughput. Wave size is a planning quantity, not an assignment-duration or completion-latency guarantee. Measure actual acceptance, queue time, failures and regressions separately.

## Predict writes and assign owners

For each candidate, record the existing semantic owner, predicted production/test/helper/fixture/configuration writes, registry intent, pinned shared reads and prerequisite dependencies. Group by overlapping writes first, then mechanic similarity and priority. Different mechanics touching one helper conflict; matching mechanics using disjoint owners can proceed together.

Use exclusive claims for normalized **exact file paths** and Oracle IDs. Include test files and generated inputs, not just production modules. Resolve directory claims to actual files before dispatch. Assign one owner to overlapping files and keep them in one coherent ownership batch. This schema requires disjoint batch claims across the sealed wave: a later same-file assignment needs a separately sealed wave or explicit roster revision preserving predecessor IDs/history, not a second overlapping batch in this wave. Separate worktrees do not make simultaneous edits to one shared file independent.

Shared read-only catalog, rules, fixtures and stable owners do not require exclusive write claims. Pin their identities. A consumer needing an unfinished version declares a dependency and waits for that version, rather than locking every reader. Compare actual submitted paths with claims before integration. Unexpected writes require explicit ownership reconciliation and affected-evidence invalidation, even when Git merges cleanly.

Give each new shared foundation one owner. Create a separate small ownership batch for its canary, with explicit roster membership and complete acceptance evidence, before releasing dependent consumers. Keep unrelated established-owner assignments running. Do not silently extract or duplicate IDs from sealed packets. Existing accepted foundations need no repeated bootstrap. This exception permits unequal packets without returning the entire campaign to small batches.

The hub owns shared registry patches, deterministic generation and serial hot-file edits. Workers return structured registry intent alongside their exact source/test patch. If a worker makes no repository edits, its write-claim list may be empty; do not invent a helper or test file merely to create a claim. The hub still integrates the intent and proves every card through the same gates. Disjoint shards may have separate owners where repository policy permits. Include hub-authored integration changes in the author roster and independent review.

## Regular bounded SpannerCG use

Use SpannerCG at meaningful mapping and impact events: preparing a new owner group, resolving uncertain callers, changing a foundation, expanding actual write scope, and checking an assembled candidate's affected owners. Ask a bounded question about related symbols and paths, normally starting with 1–3 files. Reuse the result across the relevant batch; do not repeat one query per card or request full-graph dumps.

Cache useful mapping and impact answers by source commit, authorized local-patch identity, indexed SHA and query scope. Compare graph identity with the working source. Inspect staged, unstaged and untracked local deltas for changed or absent code. Invalidate affected cache entries when those identities or dependencies change. An unchanged mapping needs no fresh call merely because another card uses it.

When SpannerCG is unavailable or stale, use bounded local inspection and record the limitation. Missing edges do not prove absence. Readers never force refreshes, clear holds or change index settings. Follow the existing controller's supported checkpoint transitions.

## Assemble whole batches and verify together

The hub is the only integration writer and test scheduler. Workers submit every assigned ID's disposition, exact patch identity, actual changed paths, dependencies, registry intent and required witnesses. Workers do not independently launch overlapping behavioral suites.

Default to rolling cohorts containing **three or four completed whole batches**, approximately **90–120 cards**. Keep each batch intact: a 35-card packet may make a cohort 95 or 125 cards. Adjust for dependency closure, queue age and measured cycle time. Do not wait for the slowest unrelated worker or a precise numeric target while useful completed work is ready. An interrupted packet remains pending; its unfinished IDs are not silently projected away.

Integrate ordered patches and hub-owned registry changes, then perform combined preflight and required generation. Derive the union of selectors and shared jobs from actual repository impact policy and applicable quick-gate output. Preserve required profiles, configuration variants and execution lanes. A common selector under two required configurations represents two obligations.

Freeze immutable candidate C and its inputs/artifacts. The hub manages asynchronous jobs against C while assembling **one successor** in another worktree. Maintain at most one frozen verification candidate and one successor assembly. Never mutate the verification tree or hard-link mutable inputs into it. Preserve actual job IDs, commands, source identities, outcomes and logs; shared jobs run once per required configuration and are not multiplied by card count.

Independent review covers the complete integrated diff and every included card's clauses, including shared-owner effects and integration resolutions. A passing cohort is checkpoint evidence. After all intended wave changes are assembled, require a **final full-wave combined gate at the exact final candidate**, covering all wave IDs and applicable interactions. Earlier cohort passes cannot prove current validity after later changes. Required CI evidence remains pending until observed at the required revision.

If explicitly requested, record whole-wave barrier mode and wait for every wave batch and prerequisite before freezing the combined candidate. Do not silently replace that mode with rolling acceptance or reduce the denominator when work blocks. The default rolling mode avoids this slowest-worker barrier.

## Repair, reconcile and admit more work

Group failures by cause and assign the narrow repair to its owner. Preserve the prior submission and seal its superseding attempt; do not treat retries as additional cards. Repairs produce a new candidate and invalidate affected evidence. Stop obsolete owned jobs, reconcile successor dependencies, and repeat affected checks and review under actual policy. Never relabel old executions as new ones.

The sealed records retain the full wave's cards and batches. A cohort's `included_ids` must equal the union of its selected whole batches, with its `cohort_id`, selected attempt identities and jobs sealed. Every assignment retains one disposition per ID. Partial cohort coverage cannot claim full-wave completion. Ambiguous attempts, foreign IDs or other global structural errors prohibit acceptance promotion. Deduplicate IDs across cohorts, retries and final revalidation.

Twelve implementers is the desired concurrency, subject to real runtime slots, provider budget, CPU/RAM/disk, process load and ready disjoint work. With **12 children total**, a dedicated mapper, hub and reviewer leave **9 implementers**, with the main coordinator separate. **12 implementers plus all three dedicated support roles require 15 children**, or 16 agents including the coordinator. Report requested and admitted concurrency accurately; fewer slots can execute the twelve assignments in successive admissions.

Use verification/review backlog and queue age for backpressure. Slow new admissions when completed work outruns the hub, and refill when it drains. Do not kill healthy workers after one busy sample. Keep independent review independent of every author and controller, even when support roles share time. Reuse existing process monitoring and the durable ledger rather than installing a second background framework. Before automatic production acceptance, the trusted real-report normalizer must be connected and verified as required by campaign state; this planning document does not establish runtime readiness.
