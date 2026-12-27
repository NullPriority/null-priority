# Scheduling for net card throughput

Use this with [operations](operations.md), [wave planning](wave-planning.md) and [acceptance](acceptance.md). The controller and ledger remain authoritative. These scheduling choices do not change the verdict contract or grant publication authority.

## Choose the next work

1. Resolve P1 imported and saved demand, P2 Commander products newest first and P3 remaining pinned legal cards. A prerequisite takes the priority of its highest consumer. Release a lower tier only into spare capacity when every higher item has a live reconciled claim or an explicit blocker, owner and next action. Missing private data is unknown. Record the specific unavailable input and recovery attempt before treating the affected work as blocked. Check that the claiming owner and assignment are still active.
2. Group eligible IDs by the actual missing behavior, production owner, required evidence and overlapping files. Batch-probe the shortlist against the selected source. Compare whole-card registration and every printed ability with the prior snapshot. A badge can hide an omitted intrinsic ability. A historical issue can already be closed. Avoid spending an author slot on a false gap.
3. Within the eligible group, compare the expected distinct affected IDs and affected decks with the work needed for the implementation, shared edits, tests, independent review and likely repairs. Estimate from the most recent comparable batches. With no observations, sample a real bounded batch first. Break ties in favor of work that releases blocked consumers or has waited longest.
4. Keep a bounded unsealed portfolio of up to 40 eligible IDs per owner. Group actual owners, roles, prerequisites, overlapping writes and generated inputs. Use the approved controller capacity. An unproved route gets one representative unless distinct mandatory branches require more.
5. Seal whole-card handoffs with every face, ruling, cost, clause, claim, independent outcome and test. Aim for ten eligible IDs on a proven route, soft maximum twenty. Explain scarce singletons. Keep one continuing owner across overlapping writes and require an acknowledged predecessor before reusing the claim.

## Staff an active team

Target 15–20 concurrently productive subagents when the user has authorized that range. Most should own card implementation. Include all support roles in the total. Reserve one independent certifier for each cohort and keep that person out of authorship and integration. A reserved seat counts against available slots but only active work counts toward throughput staffing. Report the instantaneous active count, separately for authors and support. Never count finished tasks, idle sessions or lifetime launches toward the target.

Resolve the author budget from the approved team size minus occupied or reserved support and review slots. Apply explicit user limits first. Pass the resulting author budget and initial author request to the [controller](controller.md) before sealing. Limit concurrent native builds, generation, tests and browsers separately. Respect the governor and measured CPU, RAM, disk, backlog and review capacity. Start with available independent work and increase admissions singly after canary proof, improved comparable first-pass yield and visible downstream drain. Refill a released lane immediately when there is qualified disjoint work. If an owner is blocked, route useful capacity to its prerequisites or repairs. Avoid splitting a task into brief reviews just to occupy seats.

## Size assignments by elapsed work

Target 20 minutes of useful work per author assignment, usually 15–25 minutes. Measure dispatch to complete handoff by mechanic, owner and complexity. Record external waits separately for sizing. Use the median of comparable assignments. If equivalent batches finish in eight minutes, try 2–2.5 times the work on the next proven handoff. For example, four compatible IDs can become eight to ten. Reduce scope when work routinely exceeds 25 minutes, first-pass yield drops or verification queues grow. Record the reason when a family has fewer eligible cards.

Retain the one-card canary for an unproved route. Its scope includes every material clause, production binding, behavioral witnesses, negative controls and necessary repairs. Expand only after proof. Keep the existing proven handoff target of about ten IDs, soft maximum twenty and portfolio limit of forty. Never edit a sealed roster to meet a timing target. A finished handoff goes to integration immediately.

## Plan the first hour

At the first checkpoint, count distinct unclaimed Oracle IDs whose prerequisites have passed and whose owners can implement and test every clause. That count caps immediate new assignments. Keep blocked consumers on the roadmap. If the pool is small, clear shared prerequisites while the first whole batch runs.

Send the first coherent ready handoff to the successor. Choose a generation epoch only after assessing valid payloads, cold critical-path cost, ready age and expected compatible arrivals. Reassess after fifteen minutes of ready age. Wait at most ten minutes for a named arrival with an expiry when its expected gain warrants the delay. Keep a healthy producer running.

## Before freezing

The hub batches these checks while changes are still cheap. Use existing repository readers and scripts. Record the examined files, source and inputs. Focused diagnostics can expose a blocker early. They cannot attest to complete closure.

Start with cheap checks for failures that can invalidate a long run. Try collection and class setup in each affected environment, verify database pins and exercise changed registry inventories. Investigate missing or skipped required cases before repeating slow suites.

| Changed input | Early check |
| --- | --- |
| Fixtures, dynamic lookups or test helpers | Expand shared fixture records. Match duplicate Oracle identities, print data, rulings and ownership. Inspect dynamic source and symbol pairs including importing test modules. Check class setup and the selected database. A fixture conflict can prevent the resolver from reporting additional misses. Recheck those after repair. |
| Changed source or shared contracts | Check module ownership and logical function sizes against live architecture policy. Look for stale moved symbols, shard membership, signature changes and accidental changes to adjacent mechanics. Fix the actual owner. |
| Capability or handler inventory | Check the actual retired or moved entry and its replacement. Run the owner-resolution conformance test and affected registration tests before corpus generation. After registry changes, verify packaged evidence and run `scripts/update_dungeon_room_programs.py --check` to catch stale room fingerprints. |
| Test fixtures and command-line tools | Exercise changed call signatures, registry withdrawal and shallow checkout setup in isolation. Supply the pinned database and Oracle digest to pinned checks, then verify compact checks without pinned overrides. Run the assembled compact class after the full owner manifest and current source receipts exist. |
| Choice, target, private data or browser flow | Compare actual dispatch, form schema and interaction groups to their declared owners. Require the affected authenticated browser and server path, including rejection, privacy and recovery. Use real UI traces to diagnose timing failures. |
| Compiler, native code or generated inputs | Check compiler identity and the declared transition, schema and migration readers, generated consumers and native source fingerprints. Build one matching native artifact for the combined inputs. Never infer compatibility solely from an unchanged ABI. |
| Candidate and publication | Derive focused obligations with the previous checkpoint as the explicit base. Retain the cumulative PR comparison and final combined wave. Recheck the current remote, exact reviewed commit, hooks, required CI jobs and actual repair lead time. |

Use bounded SpannerCG lookups for related owners and consumers. Pin the index SHA and compare affected local changes. Share reusable findings and retain valid owner caches. Batch old-source reads and verify that both worktree and merge-base plans keep the same symbols, paths and checks, including deletion and failure cases. Keep private data and case-level logs outside Git.

## Keep work moving

One integration writer assembles ready whole batches. Freeze one candidate and use one separate successor while verification, publication and CI proceed. Flush an earlier candidate for a prerequisite, an aging batch, a coherent first delivery or a repair. Limit the queue of finished work to what the next verification and independent review cycle can handle. A whole-wave barrier applies only when requested or at final-wave verification.

Use a single test reservation per exact candidate, selector and required configuration. Schedule compatible checks together and capture raw results once. Reserve RAM for deck hydration, builds, browsers and verification. Bound parallelism by measured headroom. Inspect terminal process state before retrying a quiet job. Never rerun the same slow suite per worker.

| Observation | Next action |
| --- | --- |
| Few ready IDs and the hub is idle | Refill proven families. If none qualify, clear the prerequisite with the most blocked consumers. |
| The oldest ready batch waits longer than a normal verification cycle | Shift workers to dependency fixes, collision checks, integration preparation and runnable evidence. Shrink the next cohort at a whole-batch boundary when necessary. |
| Multiple failures have one cause | Assign the root cause to one owner. Prove a representative failing case, repair it and cover every affected case. Preserve the failed receipts. |
| Review or verification frequently rejects a batch | Move that failure check before the next freeze. Keep stable families separate from high-rework foundations. Never subtract a failing card from a frozen cohort. |
| CI is the limiting step | Keep the successor ready. Group source changes that invalidate the same generated outputs. Publish under the real local gates, collect exact hosted reports, and reserve time for history reconciliation and another run. |

One independent certifier covers the complete cohort under the live contract. A specialist risk review supplements that decision. Validate structured guard errors, included IDs, candidate identity and both cohort flags. Exit 1 can represent a valid partial cohort. Keep all pending IDs and the final combined obligation.

## Diagnose slow delivery

Start with one measured candidate. Record the source commit, UTC start and finish, epoch, cache state, owner fingerprints, reuse decisions, command timings, idle intervals and effective parallelism. Correlate Git, generation, scheduler, test and hosted events by immutable source. Wall time follows the longest dependent chain. Overlapping worker durations cannot be added to estimate it. Compare unchanged inputs with one controlled change at a time.

| Where time went | What to check first |
| --- | --- |
| Controller and ownership | Trace the union of submissions and integration mappings once. Keep independent composition proofs. One four-pair local comparison took 16.387 s for 44 Git processes and 1.675 s for five batched processes. A larger 163-receipt trace still required two composition checks. |
| Generation | Separate misses, restores, metadata checks, full content validation and dependent owners. On one incomplete 3,050 s local warm-up the corpus accounted for 1,513 s and cohort measurements for 457 s. Fix upstream failures and coalesce semantic changes before starting another epoch. |
| History transition | Compare source commits and payload keys separately. A three-owner fixture fell back to the full check on an unchanged payload with a stale parent envelope. Current-source validation removed the fallback, but cost 2.50 s against 0.30 s for the tiny full check. Time the production owners before claiming savings. |
| Focused tests | Reserve the selector and subcase union per configuration. Compare identical sidecars, outcomes and setup costs. Two read-only architecture queries took 132 s with independent parses and 79 s sharing the parse, including a changed-input control. Keep the separate full architecture evaluation. |
| Hosted checks | Inspect dependency waits, queue time, execution and the last required job separately. In one failed run, Foundations queued for 2,839 s and ran for 541 s. The generated validation tests ran for 2,273 s. Neither figure is an estimate of the saving from removing one job. |

Each row describes a single observation. Measure a new distribution before setting budgets. Compare cold, unchanged, restored, history-only, narrow and semantic changes. Verify canonical outputs and reject altered inputs, missing receipts, changed schemas and damaged caches. Preserve strict assembly and independent review even when timings improve.

### Which results can be reused

A report hit must match the complete input fingerprint including implementation imports, upstream outputs and the database when relevant. Shared compiler edits can still invalidate the entire census. Keep those edits together. Cache import *syntax* by relative path and exact text only. File presence, output hashes, full source identity and test reservations remain current observations.

For compact validation, local verified writes maintain a discovery index under the repository's Git common directory. An unchanged test can reuse its prior lookup locations when all consulted inputs still match. New or missing helper files, imported data, changed code and damaged evidence force rediscovery. Always resolve against the current declarations and fixture database and rebuild the shard verdicts. Hosted checks and independent cold verification ignore the index. Use `QUORUNE_COLD_DISCOVERY=1` to measure a local run without it. Compare the canonical report and full closure, then check the owner receipt. A speedup in discovery alone does not predict overall run time.

For a local full compiler scan set `QUORUNE_CENSUS_WORKERS` to a tested value from 1 to 8 within available CPU and memory. It defaults to 1. The children compile ordered batches of records under the same registry and compiler identity. Only the parent reads the catalog, validates the observations, accumulates the two scopes and publishes reports. Keep one owner reservation. Both census scopes can share the same per-card observation. Separate validation still checks the current contract. The normal push hook reads every tracked file, even after a successful earlier scan.

## Measure and act

Use the existing phase ledger. Seal authenticated carry-in before authoring. Start the card throughput clock at the first observed author launch, persist that UTC instant and resume cursor, and report setup separately. Use fixed 60-minute windows from that instant across resumes. Include all elapsed waits after launch. For each hour record active authors and support, assignment durations, first-pass yield, pending counts and oldest age, stage changes by unique Oracle ID, regressions, carry-in, repairs and last-hour and cumulative net CI-accepted IDs per hour. Report the slowest gate, owner cache and CI waits and observed allowance. Keep unknowns explicit. Late evidence counts when observed. Refresh controller observations before policy expiry without moving the reporting boundaries.

Measure net accepted IDs per elapsed hour using distinct newly accepted IDs less distinct regressions since the same baseline. A repair of a newly accepted card that regressed cannot earn a second gain. Use before-and-after sets to compute the net change. Separate new whole-card playability, corrected registrations on already playable cards, tests of already correct behavior and newly ready decks. Do not count a printing, retry, additional deck appearance or prior accepted ID twice.

Track screening speed as distinct IDs first screened per elapsed hour. Report first-pass yield separately by batch. Divide fully passing first screens by batches screened. Show failures and incomplete screens in that denominator. List unscreened batches separately.

For retries, retain the cause, source, input fingerprints, selectors, configuration and start and end times. Compare repeated requests on identical inputs separately from changed-source or alternate database runs. Sum job durations for capacity planning and merge overlapping intervals for elapsed time. Report observed waits separately.

Every 30–60 minutes compare the rate, queue age, first-pass conversion, repair time, review capacity, remaining time and actual account limits. Token volume alone cannot measure allowance. If the account meter is unavailable or shared, record that limitation. When targeting the full available allowance, reserve roughly 10–15% initially for completion and repairs, then release it as obligations drain. Spend spare capacity on useful work. Avoid idle polling and repeated static reports.

Keep publication separate from integration. Review progress at the resolved publication interval and do not supersede an acceptance-capable hosted run for a routine handoff. Allow enough time for complete history, assembled verification, final-source tests, review, publication, CI and repair. Leave a recovery record before exhaustion.
