# Ownership-first wave planning

Mapper, coordinator and hub load this reference for wave mapping, dispatch and assembly. [Operations](operations.md) controls execution and delivery; [campaign state](campaign-state.md) controls sealed records; [acceptance](acceptance.md) controls verdicts. These rules apply across Codex, Gemini and Claude. Preparation authorizes planning and synthetic infrastructure checks, not card implementation, application imports, gameplay tests or index refreshes.

## Wave size and priority

Use the [card factory](../../null-priority-card-factory/SKILL.md) for dispatch and the [controller](controller.md) for existing ledger and seal requirements. Prepare about 30 eligible cards per compatible route and owner. Reserve portfolio IDs separately from mutation rights. Use the cost and queue measurements in [throughput tuning](throughput-tuning.md).

Seal the full wave roster and batch membership before dispatch. Pending, blocked, interrupted and failed IDs remain in that roster. A revision preserves its predecessor, reason and authority; removing scope never counts as implementation. Map enough ready candidates and dependency alternatives to fill the intended wave without abandoning higher-priority work. Pause mapping when the ready-wave watermark is full; resume on replenishment, dependency changes or failures instead of spending model turns polling an unchanged map.

Preserve P1 imported/saved-deck gaps, then P2 Commander precons newest first, then P3 remaining legal gaps. Prerequisites inherit their consumers' priority. Record why outstanding higher-tier work is non-actionable before dispatching lower-tier work. Ownership convenience does not reorder the authoritative queue.

Treat 40 net newly accepted IDs per elapsed hour as an initial planning benchmark unless the task specifies another. Maintain separate forecasts for authoring, qualification and hosted confirmation. Base dispatch on observed conversion and wait time. A mapped or submitted ID adds no accepted throughput.

## Predict writes and assign owners

For each candidate, record the existing semantic owner, predicted production/test/helper/fixture/configuration writes, registry intent, pinned shared reads and prerequisite dependencies. Group by overlapping writes first, then mechanic similarity and priority. Different mechanics touching one helper conflict; matching mechanics using disjoint owners can proceed together.

Use exclusive claims for normalized **exact file paths** and Oracle IDs. Include test files and generated inputs alongside production modules. Resolve directory claims to actual files before dispatch. For new work, acquire exclusive write leases only for the authorized checkpoint and unresolved writes. Requalify source before later checkpoints. Keep historical claims intact. The sealed wave schema requires disjoint batch claims across that wave. A later same-file assignment needs a separately sealed wave or explicit roster revision preserving predecessor IDs and history. Retain one owner until durable handoff and acknowledgement. Separate worktrees do not make simultaneous edits to one shared file independent.

Shared read-only catalog, rules, fixtures and stable owners do not require exclusive write claims. Pin their identities. A consumer needing an unfinished version declares a dependency and waits for that version, rather than locking every reader. Compare actual submitted paths with claims before integration. Unexpected writes require explicit ownership reconciliation and affected-evidence invalidation, even when Git merges cleanly.

Give each unproven foundation one owner and one bounded roadmap. Seal one whole-card canary, adding only representatives for distinct mandatory branches, in a separate earlier wave, verify and independently accept it, then release dependent consumers. In whole-wave mode a prerequisite cannot share a barrier with consumers waiting on its acceptance. If already sealed together, retain the block and record an authorized predecessor-linked revision preserving all IDs and prior attempts. Reuse accepted foundations. Keep independent owners working while the canary runs.

The hub owns shared registry patches, deterministic generation and serial hot-file edits. Workers return structured registry intent alongside their exact source/test patch. If a worker makes no repository edits, its write-claim list may be empty; do not invent a helper or test file merely to create a claim. The hub still integrates the intent and proves every card through the same gates. Disjoint shards may have separate owners where repository policy permits. Include hub-authored integration changes in the author roster and independent review.

## Regular bounded SpannerCG use

Use SpannerCG at meaningful mapping and impact events: preparing a new owner group, resolving uncertain callers, changing a foundation, expanding actual write scope, and checking an assembled candidate's affected owners. Ask a bounded question about related symbols and paths, normally starting with 1–3 files. Reuse the result across the relevant batch; do not repeat one query per card or request full-graph dumps.

Cache useful mapping and impact answers by source commit, authorized local-patch identity, indexed SHA and query scope. Compare graph identity with the working source. Inspect staged, unstaged and untracked local deltas for changed or absent code. Invalidate affected cache entries when those identities or dependencies change. An unchanged mapping needs no fresh call merely because another card uses it.

When SpannerCG is unavailable or stale, use bounded local inspection and record the limitation. Missing edges do not prove absence. Readers never force refreshes, clear holds or change index settings. Follow the existing controller's supported checkpoint transitions.

## Assemble whole batches and verify together

The hub retains one integration writer and one test scheduler. Testers execute only hub-reserved work on immutable inputs. Workers submit every assigned ID's disposition, exact patch identity, actual changed paths, dependencies, registry intent and required witnesses. Workers do not independently launch overlapping behavioral suites.

Predeclare independently sealable checkpoints of 5–10 whole cards on proven routes. Hand off each finished batch and continue with the next authorized batch. For repeated writes to the same files use one continuing owner and successive predecessor-linked seals after acknowledged handoff. Keep a tightly coupled family intact when needed. Choose a cohort from actual generation, test and review costs and the current capacity estimate. Flush earlier for a first delivery, dependency release, aging work, repairs or a deadline. Preserve every interrupted and excluded ID. Never split an existing seal to improve counts.

Integrate ordered patches and hub-owned registry changes, then perform combined preflight and required generation. Derive the union of selectors and shared jobs from actual repository impact policy and applicable quick-gate output. Preserve required profiles, configuration variants and execution lanes. A common selector under two required configurations represents two obligations.

Freeze immutable candidate C and its inputs/artifacts. The hub manages asynchronous jobs against C while assembling **one successor** in another worktree. Maintain at most one frozen verification candidate and one successor assembly. Never mutate the verification tree or hard-link mutable inputs into it. Preserve actual job IDs, commands, source identities, outcomes and logs; shared jobs run once per required configuration and are not multiplied by card count.

Independent review covers the complete integrated diff and every included card's clauses, including shared-owner effects and integration resolutions. A passing cohort is checkpoint evidence. After all intended wave changes are assembled, require a **final full-wave combined gate at the exact final candidate**, covering all wave IDs and applicable interactions. Earlier cohort passes cannot prove current validity after later changes. Required CI evidence remains pending until observed at the required revision.

If explicitly requested, record whole-wave barrier mode and wait for every wave batch and prerequisite before freezing the combined candidate. Do not silently replace that mode with rolling acceptance or reduce the denominator when work blocks. The default rolling mode avoids this slowest-worker barrier.

## Repair, reconcile and admit more work

Group failures by cause and assign the narrow repair to its owner. Preserve the prior submission and seal its superseding attempt; do not treat retries as additional cards. Repairs produce a new candidate and invalidate affected evidence. Stop obsolete owned jobs, reconcile successor dependencies, and repeat affected checks and review under actual policy. Never relabel old executions as new ones.

The sealed records retain the full wave's cards and batches. A cohort's `included_ids` must equal the union of its selected whole batches, with its `cohort_id`, selected attempt identities and jobs sealed. Every assignment retains one disposition per ID. Partial cohort coverage cannot claim full-wave completion. Ambiguous attempts, foreign IDs or other global structural errors prohibit acceptance promotion. Deduplicate IDs across cohorts, retries and final revalidation.

Apply [factory staffing](../../null-priority-card-factory/references/roles.md). The main coordinator dispatches. One consolidator/publisher owns integration mutations and authorized publication. Count only active work and report reserved slots separately. Reassess after 20–45 useful minutes, refill completed lanes without a wave barrier and follow the [measurement and admission guidance](throughput-tuning.md).

Use verification/review backlog and queue age for backpressure. Slow new admissions when completed work outruns the hub, and refill when it drains. Do not kill healthy workers after one busy sample. Keep independent review independent of every author and controller, even when support roles share time. Reuse existing process monitoring and the durable ledger rather than installing a second background framework. Before automatic production acceptance, the trusted real-report normalizer must be connected and verified as required by campaign state; this planning document does not establish runtime readiness.
