---
name: null-priority-card-throughput
description: Plan, run, tune or resume a Null Priority card campaign. Prepare ranked five-card assignments, consolidate and verify batches, repair shared mechanics, track independent acceptance, and stage checkpoints for CI. Use the family reference for a single engine refactor.
---

# Null Priority card throughput

Maximize net newly accepted canonical cards per wall-clock hour. Keep a single controller, one shared integration writer and one authoritative ledger. The coordinator runs at the user's selected setting. Drive the next action from events. Give long-running execution and result analysis to the test lead.

## Start or resume

1. Read the checkout instructions and [operator procedure](references/operator.md). Verify the branch, revision, outstanding work, live jobs, effective capacity, authorization and all inherited holds. Reconcile the current journal before editing. Reuse a healthy pool or generation job.
2. Use [flow.json](flow.json) for new campaigns. Overlay explicit user choices and stricter machine limits. Confirm the allowed team count once if absent. Count support roles in that total. Budget test processes separately. Finish or explicitly migrate earlier seals before changing their behavior.
3. Read [the operating contract](references/flow.md) and [role handoffs](references/roles.md). Run `python scripts/flow.py settings` from this skill directory using the selected checkout's interpreter. Give each agent its role, relevant evidence, files, base, constraints and next handoff.

## Keep the work moving

- **Coordinator**. Stock two rounds ahead. With 12 authors, that means 24 ready packets covering up to 120 distinct cards beyond work in flight. Refill at 18 packets or 90 cards. Recompute after a pull, return, conflict, change of base or priority, and at the configured recovery interval. Assign the next compatible claim as soon as a worker is free. If the user says finish the current batch, stop new assignments, include every outstanding packet and keep repairs moving.
- **Queue**. Use [the planner](references/queue.md) for a hybrid pull queue. Predict ownership from actual compiler, engine, tests and fixture paths. Pre-group precon demand by deck, then shared owners and mechanics. Group P3 by verified original expansion and shared implementation. Split large sets or decks into packets of five. Respect requests, priority, prerequisites and aging before optimizing locality. Unknown printing stays eligible under the normal ranking. One card may satisfy multiple decks.
- **Authors**. Use Medium or Light. Implement five cards together on a private worktree, including executable positive and negative controls. Review your own changes against the frozen checklist, inspect the diff and submit hashes and missing coverage. **Do not run tests or builds as an author.** Hand off promptly. Continue pulling work while tests run unless the run is draining. Use [card-family consolidation](../null-priority-card-family-consolidation/SKILL.md) for shared owner decisions.
- **High test consolidator**. Be the only integration writer. Integrate submitted deltas, review every test for the claimed effect, add missing witnesses, and freeze the combined candidate at about 30 distinct submitted cards. Drain smaller tails and avoid indefinite waits. Build one [parallel verification plan](references/verification-plan.md) covering both catalogs, existing regressions, production, native and browser gates. Start with eight test jobs across both catalogs if measured costs fit. Leave 2 GiB free after projected job costs and supervisor overhead. Pause new starts if either physical memory or commit headroom reaches the floor. Require two healthy readings before resuming. Checkpoint slow work between phases. Schedule each fixture group together across author boundaries. Send every failure to all affected owners with the checked revision and first failing case.
- **Repair**. Acknowledge and preserve the submitted tip before updating an author's checkout. Return the frozen SHA, affected IDs, failing selector, actual and expected results and retained ownership. The original author refreshes onto that SHA, self-reviews a minimal correction and resubmits. The consolidator retests the failures and every dependent obligation. Keep unaffected workers busy.
- **Rust performance reviewer**. Assign one Medium agent within the approved team. Follow [Rust performance review](references/rust-performance.md) on new integration snapshots or measured profiles. Return a proposed patch, parity cases and timing evidence to the coordinator. The consolidator verifies and lands approved work between immutable runs.
- **Independent verifier**. A separate Medium reviewer checks the complete integrated behavior and evidence using the [acceptance contract](references/acceptance.md). The author and consolidator cannot approve their own changes. Report registration, weighted progress, local acceptance, CI and deployment separately.
- **Checkpoint agent**. At 500 net accepted cards or three elapsed hours since the last checkpoint, whichever comes first, prepare the exact release diff and CI checks outside the active writer. Commit and push only under the user's authority and the [publication procedure](references/operations.md). Pin one reviewed SHA, keep hosted work alive and feed failures back to the consolidator. Preserve unpublished work. A checkpoint is never automatic permission to publish.

## Operating limits

### Reduce rework

Use one short handoff per owner and one independent decision per integrated candidate. Run the [first-pass checks](references/verification-plan.md#first-pass-checks) before an expensive batch. Put prior failures, actual registration and negative controls first. Build one coverage map keyed by the content of the dependencies. Keep distinct results for implementation, local behavior, independent acceptance and hosted CI. Avoid sending multiple agents to review the same unchanged patch.

Honor explicit stop rules, including any usage window reaching its configured remaining allowance. Use a shorter verification tail ahead of a known stop. Preserve rejected evidence and unmerged work. Keep [measured performance guidance](references/overnight.md) and [hourly reports](references/throughput-tuning.md) current. Distinguish active authors, running processes, blocked time and prepared inventory. Record the next experiment, rollback criteria and restart state before handing off.
