# Campaign operations

Load this reference for coordination, mapping, integration, resource control or delivery. Implementers receive only their relevant contract. Load exactly one provider reference. The acceptance contract remains the authority for card and deck verdicts.

## Run identity and early preflight

Distinguish preparing the skill from executing an authorized campaign. Configuration work does not install a persistent background goal. Current campaign authorization covers routine dispatch, refills, repairs and resource adjustment within its scope; do not revive an obsolete numeric permission prompt or ask for a number from 0–128. Publication and merge still follow the current user's boundaries.

Start from the actual working source. Inspect the current branch, relevant local changes, untracked files, other worktrees, claims, upstream, PR head/base and CI. Preserve user changes. Do not reset, stash away or replace the source with a fresh origin copy. Materialize an isolated source snapshot when necessary, recording its commit and authorized local patch digest. Fetch only when the repository workflow requires current remote information, without changing the working source.

Resolve `source`, `integration_target`, provider, current authorization, budget constraints, runtime limits and evidence location in the run ledger. An explicit current request takes precedence over a saved setting. Resolve a moving target to its current commit before integration; never infer `main`, a historical PR number or a sample branch. If the target is unresolved, mapping and safe preparation may continue; target-dependent mutation cannot guess it.

Read scoped instructions and the repository workflow, card implementation and CI guides. Use the worktree-local CPython 3.12 environment and readiness command. Before expensive dispatch or verification, inspect:

| Input | Early check |
| --- | --- |
| Snapshot/configuration | Catalog, rulings, format/profile and rule pins; active settings and shard-reader configuration |
| Claims | Oracle IDs, files, shared owner, registry shards, dependency order and exclusive writer conflicts |
| Source/build | Exact compiler identity, production registry/evidence fingerprints, native build and fixtures |
| Structure | Architecture ownership, growth and affected package boundaries using the code-health guide |
| Derived outputs | Generator inputs, outputs and dependencies from `platform/generated-artifacts.json` joined with `platform/change-impact-policy.json` |
| Renamed/moved symbols | Import consumers, test selectors, monkeypatch/mock patch targets and generated references to the former owner |

Keep receipts and the ledger outside Git and outside disposable worktrees. Record identities, commands, selector lists, outcomes, logs, independent review, current CI head and next action. Store hashes and evidence paths instead of private packets, raw capabilities or live game records. On resume, verify the source and dependency identities rather than trusting a prior success label.

## Queue and dependency mapping

Keep the original authoritative queue immutable. Reconcile removals, exclusions, current findings and saved receipts by Oracle ID. Skip only a current accepted receipt for the applicable snapshot or an active disjoint ownership claim. Failed, stale, unknown or incomplete items return to repair or verification with priority and reason intact.

Use P1 imported/saved-deck gaps, P2 Commander precons newest first, then P3 remaining Commander-legal catalog gaps. Do not dispatch lower-priority work while higher-priority work is actionable. Dependencies needed to unblock a higher tier belong to that tier. Record why outstanding higher-tier items cannot proceed; only an applicable current user direction changes the order or fallback scope.

Keep 150–400 candidates mapped ahead, without treating that inventory as a single implementation batch. Build deterministic catalog, rule, dependency, owner and test indexes once per snapshot. Read matched rows from `rules/mechanic-index.json`, `rules/conformance-cases.json`, `rules/dependency-graph.json` and `rules/profile-applicability.json`; use repository readers for sharded capability and evidence data. Reuse existing `quorune` semantic pieces and inspect the actual `simctl pieces` interface. Join them to change-impact and generated-artifact policy. This is a derived dispatch view, not another semantic registry.

Group shared-owner consumers into 5–20-card assignments with disjoint paths and IDs. A foundation assignment implements one bounded shared contract and its canary, with named downstream consumers. Prefer reusable typed owners and parameterized templates over duplicate helpers, card-name dispatch ladders or fallback paths. Keep choice, activation, movement, replacement, replay and projection contracts intact. Shared or novel rules need a clear owner and the provider's qualified route; do not accumulate unintegrated draft foundations.

Prove one representative canary per new shared mechanism through the full acceptance contract before expanding that mechanism's consumers. A failed canary blocks its dependent queue, not unrelated established families. Reuse warm workers for adjacent consumers and repairs; refresh only when stale context or reorientation costs more than a concise handoff. Do not recursively spawn untracked workers.

For saved decks run `scripts/deck_priority.py --store STORE --db DB --output PRIVATE_JSONL` with the pinned catalog. It includes active definitions and coverage requests, including previously green IDs. Inspect `review.disposition`. Use `--all-cards` for a separate legality-independent audit and `--include-removed` for historical review. Run `--deck-summary` separately with a distinct output for whole-deck checks and strict commander registration. Keep outputs private and outside Git.

For compact precon diagnostics, resolve this skill's `scripts/audit_precons.py` to an absolute path and invoke it from the repository root with `--db DB --precons CACHE ID [ID ...]`. Compare rows with gameplay witnesses. A green diagnostic can still conceal deferred clauses or empty bindings; it never authorizes pruning by itself. Group precon SKUs by board and summed copies per Oracle ID, preserving command zones, alternate printings and release metadata. Keep companion, token, plane and scheme scope explicit.

## Dispatch and live resource control

Use current runtime/model inventory and live CPU, available RAM, free disk, worktree/build footprint, process tree, ready assignments, test queue, provider limits and remaining budget. An initial resource-permitting layout is root plus 12 subagents: mapper, hub, independent reviewer and nine implementers. Count every active agent, including retries and support roles, against actual runtime limits. Do not silently impose a fixed eight-agent cap or force this layout when fewer slots or less ready work exist.

Refill when capacity and useful disjoint work are available. Hold expansion and drain verification when queue age, retry cost, memory pressure or contention rises. Let later refills shrink rather than terminating healthy owned work merely because a sample is busy. Parallel test processes and native builds consume the same resource budget; use one native builder and isolated build targets. Forecast peak demand for the verification candidate and the next assembly before launching workers.

When available, the existing `scripts/governor.py` is an advisory sampler, not an agent launcher, queue controller or authorization source. Read its actual interface and supply measured inputs. A script should collect periodic samples and wake the coordinator on a decision, completion or material failure. Do not spend model turns polling unchanged process state. Missing token metering means unknown cost, not zero cost and not a permanent two-worker policy. Use available provider/runtime limits and observed retries while preserving the user's actual budget. Missing safety-critical resource measurements require measurement or a documented conservative capacity, not invented readings.

Each fresh worker gets an isolated brief: source and patch identities, priority, exact paths/IDs, owner claim, full relevant Oracle clauses/rulings, expected behavior, matched dependencies, check selectors, submission format, execution mode and acceptance requirements. Do not inherit the full conversation. Include this instruction:

> Send the exact commit or complete patch identity and affected selectors to the test hub. Do not independently run pytest, unittest or Playwright. Run only the bounded preflight explicitly assigned by the hub and allowed by the current user scope. In source-authoring mode, do not execute imports, syntax checks, builds, generators, gates or other verification; hand off those obligations as deferred.

Batch overlapping preflight and behavioral obligations through the hub on a coherent candidate, preserving every required check and its input identities. Move slow imports, compiler checks and other shared setup to the hub rather than repeating them per worker. Record an exact patch identity for any uncommitted submission. Ordinary workers do not claim acceptance from their local preflight. An explicit no-verification scope is temporary and never changes the acceptance contract.

## Integration and asynchronous verification

One controller owns integration, registry writes, generator ordering and test scheduling. Its model is selected in the provider reference. The controller schedules scripts; it does not remain blocked while each test process runs. The normal pipeline has one frozen candidate under verification and one next candidate being assembled. Keep worker assignments bounded while the queue drains. Increase pipeline depth only for demonstrated benefit within current resources and dependencies.

Start with acceptance groups of 10–30 related cards, adjusted for shared dependencies, check duration, first-pass success and review latency. A group is a coherent exact candidate, not a requirement to wait for unrelated work. Integrate ordered commits, serialize shared writes, run required generators once on the stable candidate and freeze its commit. Check the actual combined result, including serialized registry updates.

Launch scripted asynchronous checks in a separate verification worktree at that frozen commit with immutable prepared inputs. Never test a tree the controller is modifying, use hard links to mutable inputs, or overwrite its native build. Record process IDs, command, environment, native identity, fixture identity, start/completion, exit status and log paths outside that worktree. While it runs, assemble the next candidate in a different worktree, with its dependency on the in-flight candidate recorded.

Use the actual quick-gate dry run and authoritative policy join to derive focused checks and generators. A changed shared owner expands the affected set through that policy. Whole-candidate independent review and required checks must identify the same exact acceptance commit. A repair, rebase, generator update, registry write or changed dependency produces a new candidate. Invalidate affected evidence, rerun required checks and obtain review for the resulting exact commit. Earlier receipts may aid diagnosis; do not blindly carry their verdict across hashes. Any check reuse must be explicitly permitted by repository policy with verified unchanged inputs and recorded provenance; it is not a new exact-commit receipt.

Run each required cohort without stopping at the first ordinary assertion. Cluster failures and return one representative trace per cause, affected IDs, exact log path and candidate identity. Route repairs to the original worker where useful. After three repair rounds without closure, quarantine that cluster with a concrete next diagnostic; keep unrelated ready work moving. Do not repeat an unchanged failing command without a reason. Verify production registration and the pinned catalog, then the compact CI database independently. Native parity gates and applicable format, documentation, secret and artifact checks remain required.

## Acceptance, cleanup and publication

Apply the acceptance reference to every card and the complete candidate. The reviewer examines actual source, the full diff, clause-to-owner mapping and evidence, not sampled cards or worker summaries. A known blocker remains explicit; never turn missing proof into an override or synthetic promotion.

The hub owns worker cleanup immediately after exact integration, required checks and independent review have succeeded. Do not wait for a final PR merge:

1. Verify the worker's exact changes survive in the accepted integration candidate. Preserve its commit/patch identity, acceptance receipt, logs and resume details outside the disposable worktree.
2. Stop only the processes owned by that worker, including test/server/build children, and release its claims. Preserve running work owned by anyone else.
3. Inspect tracked, untracked and ignored content. Preserve needed artifacts and every user/unknown file; remove only known disposable owned scratch. Never use blanket reset or clean to make removal succeed.
4. Use non-forced `git worktree remove PATH`. Use `git branch -d BRANCH` for branch cleanup. If cherry-picking leaves Git unable to recognize the branch as merged, retain the reference with its reason instead of using `-D`. A blocked cleanup is an explicit remaining item, not a claim of completion.

Before an authorized commit/push, inspect scoped instructions, staged paths, exact base/head, quick-gate plan, shard membership, compiler/native identities and architecture/artifact/secret gates. Respect blob and sharding limits. Run `cargo fmt --check` for Rust changes and documentation validation where applicable. Do not commit private catalogs, reports, credentials, raw logs, hidden packets or machine-local paths.

Use the current authorized publication lane and existing hooks/protections. A remote advance requires safe reconciliation and verification of the resulting candidate. Never force push, publish to an inferred default branch, cancel useful CI without cause or merge without current authorization and required approvals. CI results apply to their actual head and workflow attempt. Keep successor work isolated from a pending candidate; a failure in the predecessor invalidates dependent successor assumptions.

Use a supported scheduler only when persistent monitoring is authorized; a prompt does not install one. During a live authorized run, scripts can schedule checks and notify on changes. Record current head, attempt, actionable failures and next check. If no workflow starts, report and investigate that fact rather than reporting green.

Report net newly accepted unique IDs minus regressions, complete-deck closures, first-pass success, median turnaround, oldest verification wait, retry/conflict causes and resource/budget pressure. Forty routine accepted cards/hour is a target requiring measurement: 150 takes 3.75 hours and 400 takes 10 hours at that rate. Foundations and repairs can take longer. Count coordinator, worker, review, verification, failed-attempt and repair tokens once; cached input is a subset, and reasoning already included in output is not added again. Unknown usage stays unavailable. For a nonpositive net gain report raw spend and loss rather than an efficiency ratio. Leave an exact resume point for every pending check, assignment and unmerged change.

## Shared operations and Windows reruns

Group residuals by the missing operation across cards and faces. Keep one owner and one prerequisite patch for a shared contract, with independent witnesses for every affected card. Split families when timing, costs, choices or mutation differ. Preserve sealed handoffs, selector lists and receipts outside disposable checkouts.

For long Windows command lines, write the exact unique pytest selectors one per line to a private UTF-8 file and pass it as a quoted single argument ("@FILE"). Regenerate after renames or additions. Compare collected identities and subtest results with the requested list and verify the normal Commander profile as well as standalone audits.
