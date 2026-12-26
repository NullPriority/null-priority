# Scheduling for net card throughput

Use this with [operations](operations.md), [wave planning](wave-planning.md) and [acceptance](acceptance.md). The controller and ledger remain authoritative. These scheduling choices do not change the verdict contract or grant publication authority.

## Choose the next work

1. Resolve P1 imported and saved demand, P2 Commander products newest first and P3 remaining pinned legal cards. A prerequisite takes the priority of its highest consumer. Release a lower tier only into spare capacity when every higher item has a live reconciled claim or an explicit blocker, owner and next action. Missing private data is unknown. Record the specific unavailable input and recovery attempt before treating the affected work as blocked. Check that the claiming owner and assignment are still active.
2. Group eligible IDs by the actual missing behavior, production owner, required evidence and overlapping files. Batch-probe the shortlist against the selected source. Compare whole-card registration and every printed ability with the prior snapshot. A badge can hide an omitted intrinsic ability. A historical issue can already be closed. Avoid spending an author slot on a false gap.
3. Within the eligible group, compare the expected distinct affected IDs and affected decks with the work needed for the implementation, shared edits, tests, independent review and likely repairs. Estimate from the most recent comparable batches. With no observations, sample a real bounded batch first. Break ties in favor of work that releases blocked consumers or has waited longest.
4. Give most available authors established families of 30–60 eligible cards. Expand to 60–100 after clean representative results with low rework and stable review time. Keep one further assignment mapped per productive owner. Refill before the current one drains. For each unproven mechanism map a 10–30-card roadmap and seal a 1–5-card canary in an earlier wave. Keep difficult work moving even when mature families have better short-term yield. When only foundations are eligible, work those or their specific blockers.
5. Give the owner an immutable source packet with all faces, rulings, material clauses, independent outcomes, named scenarios and registry intent. Preplan independently sealed 10–20-card handoffs where possible. Send each completed batch to the hub and continue the next authorized one. Serialize overlapping writes through the same owner and predecessor-linked seals. Reuse a parameter matrix and reconcile actual card, face, ability and branch sets including negative cases. Preserve individual failures.

For an unqualified execution path, pilot 5–10 real cards with 3–6 authors if the available scope permits. Prove production execution, actual reviewer metadata, normalization and reconciliation before expanding that path. A smaller passing whole batch suffices. On resume, audit existing evidence and qualify only a changed or previously unproven path.

## Plan the first hour

At the first checkpoint, count distinct unclaimed Oracle IDs whose prerequisites have passed and whose owners can implement and test every clause. That count caps immediate new assignments. Keep blocked consumers on the roadmap. If the pool is small, clear shared prerequisites while the first whole batch runs.

On a qualified path, send the first ready handoff, typically 10–20 cards, without waiting for a full cohort. Ramp toward the normal sizes as clean batches clear review and verification. If repairs consume the next cycle, reduce the next planned assignment at a whole-batch boundary.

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

## Measure and act

Use the existing phase ledger. At each checkpoint, normally every 20–30 minutes, record the delta, current SHA, unique IDs at each stage, oldest ready age, open failure clusters, live jobs and recovery point. Preserve the original endpoint across resets. Record authored, integrated, reviewed, verified, published, accepted and deck-ready states separately.

Measure net accepted IDs per elapsed hour using distinct newly accepted IDs less distinct regressions since the same baseline. A repair of a newly accepted card that regressed cannot earn a second gain. Use before-and-after sets to compute the net change. Separate new whole-card playability, corrected registrations on already playable cards, tests of already correct behavior and newly ready decks. Do not count a printing, retry, additional deck appearance or prior accepted ID twice.

Track screening speed as distinct IDs first screened per elapsed hour. Report first-pass yield separately by batch. Divide fully passing first screens by batches screened. Show failures and incomplete screens in that denominator. List unscreened batches separately.

For retries, retain the cause, source, input fingerprints, selectors, configuration and start and end times. Compare repeated requests on identical inputs separately from changed-source or alternate database runs. Sum job durations for capacity planning and merge overlapping intervals for elapsed time. Report observed waits separately.

Every 30–60 minutes compare the rate, queue age, first-pass conversion, repair time, review capacity, remaining time and actual account limits. Token volume alone cannot measure allowance. If the account meter is unavailable or shared, record that limitation. When targeting the full available allowance, reserve roughly 10–15% initially for completion and repairs, then release it as obligations drain. Spend spare capacity on useful work. Avoid idle polling and repeated static reports.

For a long authorized run, aim for coherent reviewed checkpoints roughly every three hours. Adjust to actual CI durations and dependency readiness. Work backward from the original endpoint using observed times for generation, independent review, publication, hosted reconciliation and the repair run. Preserve a usable recovery record before time or allowance expires.
