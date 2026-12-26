# Campaign operations

Coordinator and hub load this reference, [wave planning](wave-planning.md), and demand-load [campaign state](campaign-state.md) for ledger, handoff and guard operations. Select only the active provider reference. The acceptance contract controls verdicts; load code-health guidance for ownership or structural changes. Workers receive sealed assignments, not the full conversation.

## Scope, source and delivery

Preparation permits metadata inspection and synthetic infrastructure tests only. Do not implement cards, import application code, run card/game tests, execute gameplay, build native code, generate outputs or launch behavioral gates. Commands below apply only within an authorized campaign. Configuration does not install a background campaign. Preserve current authorization across routine dispatch, repairs and provider handoffs; do not revive obsolete numeric permission prompts.

Resolve the user-selected delivery branch, valid saved run and live Git/PR metadata. With an active matching PR, record its head as `delivery_branch` and its actual merge destination as `pr_base`, with live SHAs. With no active PR, retain the selected source and prepare locally; do not guess a merge base or treat a merged PR as still open. There may be at most one active campaign PR. Create the next sole PR only under existing publication authority with resolved source/base, never a competing task PR. Preserve tracked, untracked and ignored changes, other worktrees and claims. Never reset/stash away the source, substitute a fresh origin tree or fall back to `main`. Resolve genuine target ambiguity before target-dependent mutation; safe preparation and mapping may continue.

Record source commit plus authorized patch digest, provider, execution scope, budget, runtime limits and evidence location. One root coordinator and one integration writer govern the campaign across providers. Transfer their ledger/leases explicitly; do not run unsynchronized coordinators. Read scoped instructions and current workflow/CI guides. Keep durable state, logs and receipts outside Git and disposable worktrees. Resume by reconciling actual identities, jobs, claims and dispositions.

## Preflight together before expensive work

Use the worktree-local CPython 3.12 environment and repository readiness procedure when execution is authorized. Predict these dependencies before dispatch, then check them together on the assembled change before expensive gates:

| Area | Required closure |
| --- | --- |
| Inputs | Catalog/rulings/rules/profile pins, snapshot environment, native identity and fixture closure |
| Ownership | ID/path leases, shared owners, registry shards and dependency order |
| Tests | Shard assignment/reader configuration, exact selectors, compact and pinned inputs |
| Compiler/generation | Compiler identity, registry/evidence fingerprints; generators joined from `platform/generated-artifacts.json` and `platform/change-impact-policy.json` |
| Structure | Architecture ownership/growth, imports, moved-symbol callers, monkeypatch/mock targets and generated references |

Stop obsolete task-owned jobs when a candidate is known invalid. A repair gets a new candidate identity; do not keep expensive scans running merely to complete a checklist.

Before dispatch, map the upcoming verification obligations to supported report
producers and actual runtime collectors. Complete-manifest shard parsing does not
supply evidence for an arbitrary focused selection. Preserve collected IDs, raw
runtime source, candidate-local discovery and ledger-wide execution identities.
Qualify unsupported lanes through the [state contract](campaign-state.md#qualify-each-evidence-lane-before-dispatch)
before relying on their results. Keep this check at wave preparation, not as a
repeated full-suite requirement for every card.

## Map and seal the queue

Preserve the authoritative queue. Reconcile by Oracle ID and current snapshot; skip only valid accepted evidence or an active disjoint claim. Failed, stale, unknown, missing and incomplete work retains priority and an explicit next action. Prioritize P1 imported/saved decks, P2 Commander precons newest first, then P3 legal catalog gaps. Higher-tier prerequisites retain that tier. Record why outstanding higher-tier work is non-actionable before lower-tier dispatch.

Map a replenishable queue of ready families using [wave planning](wave-planning.md) and [throughput tuning](throughput-tuning.md). Exclusively claim exact production, test, helper and fixture paths. Pin shared reads and assign registry and generator changes to the hub. Split or serialize actual conflicts. Build catalog, rule, owner and test indexes once per snapshot. Read matched mechanic-index, conformance-case, dependency-graph and profile-applicability rows through repository readers for shards. Inspect the actual `simctl pieces` interface and reuse executable semantic owners. Keep the dispatch view separate from the registry.

Seal exact assigned IDs, faces, full material clauses/rulings, source/input identities, claims, owner dependencies, selectors and expected witnesses before dispatch. Require one returned disposition per ID; missing/duplicate IDs fail reconciliation. Workers cannot prune the queue, waive clauses, change classifiers/thresholds or award acceptance. Give each new shared mechanism one owner and a fully accepted canary before expanding its consumers; unrelated established families continue. Reuse warm workers where helpful. Record production and test lines added, reused or removed and the ownership decision; impose no deletion quota.

In an authorized campaign, run `scripts/deck_priority.py --store STORE --db DB --output PRIVATE_JSONL` against the pinned catalog and inspect `review.disposition`. Use `--all-cards` for separate legality-independent auditing, `--include-removed` for history, and a separate `--deck-summary` output for whole-deck/strict-registration checks.

Resolve this skill's `scripts/audit_precons.py` to an absolute path; invoke from the repository root with `--db DB --precons CACHE ID [ID ...]`. Diagnostics never replace gameplay witnesses or authorize pruning. Group SKUs by board and summed Oracle copies; retain command zones, printings, releases and companion/token/plane/scheme scope. Keep outputs private.

## Dispatch and capacity

Use actual runtime limits, granted team size, active roles, CPU, RAM, disk, process trees, build footprints, queue age and available allowance. Record the admitted team including support roles. Keep one integration writer and publisher. One independent certifier covers the complete cohort. Assign selective risk reviews separately. If review is saturated, shift workers to prerequisites, reproducible repairs and evidence preparation, then reduce the next cohort until review catches up.

Refill useful disjoint work when capacity permits. Drain growing verification/review queues; reduce future admissions rather than killing healthy work after one busy sample. Count native builds, test children and browsers in the same host budget, with one native builder and isolated targets. The existing `scripts/governor.py`, when available, is advisory: inspect its interface and use measured inputs. Scripts monitor processes and notify decisions/completions; models need not poll unchanged state. Unknown usage is not zero or a permanent two-worker cap.

Every brief specifies allowed execution. Workers submit exact commits or complete patch identities and affected selectors to the hub; they do not independently run pytest, unittest or Playwright. Permit only explicitly assigned bounded preflight within user scope. Source-authoring mode defers imports, syntax checks, builds, generators and verification. Batch overlapping setup/checks at the hub without dropping obligations.

## Freeze, verify and advance

Use rolling whole batches unless the user requests a whole-wave barrier. Integrate ordered changes, serialize shared writes, perform the [early checks](throughput-tuning.md#before-freezing) and required deterministic generation, then freeze candidate C. Seal included IDs, current attempts, jobs and selectors against the complete original wave roster. Verify asynchronously in a separate worktree with immutable inputs and native artifacts. Never modify that tree or hard-link mutable inputs. Record process identity, command, environment, input hashes, selectors, start, end, exit and immutable logs. The final wave requires a combined candidate covering every original ID. Blocked or pending IDs preclude a completion claim.

The same hub owns the test process registry and may assemble one dependent successor in another worktree while C verifies. Testing is asynchronous process work, not an idle second coordinator. Keep the persistent indexed/consolidation checkout at C until its supported transition completes; never let successor assembly mutate C, its fixtures, reports or build artifacts. A repair/rebase or changed dependency invalidates affected evidence and successor assumptions. Independent reviewers cover the full integrated diff and every card's clauses against the same candidate. Reuse checks only where repository policy explicitly permits verified unchanged dependencies; preserve provenance and never relabel an earlier result as a new execution.

When using the current persistent SpannerCG integration controller, its checkout must remain at C through authorized `Integration.ps1 -Mode Push -ReviewedCommit C`, then `-Mode Finish`, `-Mode Sync` and `-Mode Begin`, each after the preceding step succeeds. Substitute the reviewed full SHA, never a moving HEAD. Assemble the successor elsewhere until that transition completes. Push targets the selected PR head; Finish requires clean local/remote equality. Revalidate selection before controller actions: its automatic default-branch fallback is not campaign authority. This transition depends on publication authority and a valid target. Without that authority or a verified local-checkpoint controller operation, retain C and the bounded successor; do not claim an indefinitely advancing unpublished rolling pipeline or bypass the hold. Complete the missing controller capability before relying on that mode.

Use bounded SpannerCG queries during wave mapping, before shared-owner edits and when computing integrated test impact. Record query/source/index identities and reuse owner answers on unchanged inputs. Requery for unexpected consumers, scope drift, shared-contract changes or relevant failures, not once per card. Check the graph at each accepted checkpoint. The 30-minute watcher can skip a held/changed checkout; overlapping launches are ignored. A consolidation hold persists until supported Finish/Park handling. Never remove holds/locks to force refresh. Check indexed SHA/receipts against the working source and inspect changed paths locally. Local-only checkpoint indexing requires an explicit supported controller extension and separate identity/receipts; the existing watcher does not provide it. Preserve/reconcile a changed or closed PR through supported Park recovery. An obsolete explicit PR pin can block refresh after merge; record and repair the selection using the current authorized branch, without clearing holds or silently adopting another target. If Park itself requires now-unavailable live metadata, preserve local changes/recovery refs and diagnose that controller limitation before proceeding.

## Checks, CI and publication

Use the [controller](controller.md) to reconcile the live target, reserve exact configurations, inspect unchanged actions and track owner and history budgets. Distinguish a committed tuple from an explicit preview. Keep CI on its event checkout.

Derive required focused checks/generators from the actual quick-gate dry run and authoritative impact policy. Maintain three related scopes: cumulative delivery/PR effects against the resolved base, checkpoint delta against the preceding accepted checkpoint, and the final wave's combined required behavior at its exact candidate. Before an active PR exists, use only the explicitly resolved delivery base; do not infer one. A narrow checkpoint pass cannot discharge cumulative PR obligations. Track actual head, workflow attempt and pending required gates.

Follow current local breadth limits: exact new behavior and smallest affected owner/interaction witnesses locally; broad regression, operating-system/package matrices, replay/privacy shards and browser certification in exact-head public CI unless an applicable exception authorizes otherwise. Preserve production registration, pinned/compact verification, native parity and applicable architecture, format, documentation, secret/artifact gates in their required execution lane.

Run `python scripts/quick_gate.py --dry-run --base <prior-checkpoint>` in the candidate environment and save the plan. Retain a separate plan against the resolved PR base. Compare the affected modules with the sealed methods and shared obligations before freezing. Recheck changed consumers of a shared graph result against the local diff.

The hub reserves one selector union in a shared campaign evidence root for each candidate, suite, backend, platform and sealed environment. Include the real catalog, native artifact and build inputs, fixture data and execution configuration in the candidate snapshot. A new execution ID cannot authorize a second launch of the same configuration. On a duplicate, inspect the existing reservation and its dispatch. Reconcile the original process and receipts. If process creation failed, preserve the attempt and use a new execution ID. A changed input requires a fresh identity and affected checks. The reservation itself provides no passing evidence.

Collect ordinary assertion failures by cause and return affected IDs, representative trace, log and candidate. Do not repeat unchanged failures without a reason. After three unresolved repair rounds, quarantine the cluster with its next diagnostic; unrelated work continues.

Use current fast-push hooks and protections, including `scripts/validate_repository.py --fast-push`. Ordinary source publication does not require a local finalization receipt, separate generation branch or manual workflow dispatch. Inspect staged scope, outgoing refs, impact/shard/compiler/native identities and applicable non-behavioral gates; respect blob/sharding limits, run `cargo fmt --check` for Rust and documentation validation when applicable. Never publish private catalogs/logs, credentials, hidden packets or machine paths. Remote advances require safe reconciliation and fresh affected evidence. No force push, inferred branch, unjustified CI cancellation or unauthorized merge. Missing CI is pending/investigation, not green.

If required card evidence can run only in CI, publish the reviewed candidate under its actual publication gates while those card verdicts remain pending. Publication eligibility and card acceptance are separate; do not require evidence from an unpublished CI revision before the authorized push that creates it.

For Windows command-length limits, store exact unique pytest selectors one per line in a private UTF-8 file and pass one quoted `"@FILE"` argument. Regenerate after renames/additions; reconcile collected identities and subtests with the requested list.

## Acceptance, cleanup and measurement

Only the hub records acceptance after guard reconciliation, independent review and every applicable acceptance obligation in its designated execution lane. Candidate promotion is atomic: a malformed global receipt, missing shared job/selector or failed included card prevents any accepted IDs for that candidate. Retain diagnostics and historical valid checkpoints. To isolate a bad batch, build and seal a new candidate without that batch, recompute impact and acquire its required evidence; never subtract a failure from a still-failing candidate's counters. A locally verified candidate awaiting required card evidence in CI remains pending. Keep checkpoint acceptance, current validity, final-wave completion, deck readiness, PR CI and merge status distinct; a general PR status never substitutes for card proof.

After exact integration, required cohort checks and independent review succeed, clean owned workers without waiting for PR merge:

1. Preserve accepted changes, commit/patch identity, evidence, logs and resume details outside the worktree.
2. Stop only owned processes/children and release their claims.
3. Inspect tracked, untracked and ignored content; preserve needed artifacts and all user/unknown files. Remove only known disposable owned scratch.
4. Use non-forced `git worktree remove PATH` and `git branch -d BRANCH`. Retain an unexplained/cherry-picked recovery reference rather than `-D`, reset or blanket clean; record blocked cleanup.

Apply the same rule to finished verification worktrees when no live job needs them. Preserve the persistent graph checkout, next assembly, durable state and recovery refs. A blocked cleanup retains an explicit owner and next action.

Measure net newly accepted unique IDs minus regressions, deck gains/losses, first-pass acceptance, turnaround, oldest queue age, retry/conflict causes and resource pressure. Deduplicate distinct job executions, shared per-card receipts and response usage; summed overlapping step time is not elapsed time or utilization. Include root, mapping, implementation, hub, review, failures and repairs. Cached input and reasoning output are subsets, not additions; historical/unattributed usage stays separate. Unknown measurements stay unknown. Report raw spend/loss for nonpositive net gain. Forty/hour is a measured target, never a completion claim. Leave an exact resume point for every pending item.
