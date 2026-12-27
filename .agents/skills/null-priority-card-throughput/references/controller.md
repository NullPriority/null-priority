# Throughput controller

Use the [card factory](../../null-priority-card-factory/SKILL.md) for scheduling and [its operator procedure](../../null-priority-card-factory/references/operator.md) for migration. The following commands support inspection, compatibility and existing gates. Never start competing dispatch while the factory holds authority. Use the established Python 3.12 environment at the selected controller checkout. All examples use the same hub. Input and evidence files stay outside Git. The hub has no persistent background process.

```powershell
$python = '.\.venv\Scripts\python.exe'
$hub = '.agents/skills/null-priority-card-throughput/scripts/hub_evidence.py'
& $python -I -B $hub target inspect
& $python -I -B $hub target validate
& $python -I -B $hub explain $request --context $limits
& $python -I -B $hub plan $request --context $limits --snapshot $state --now $utc
& $python -I -B $hub status $ledger
```

## Selecting the active delivery

Only the coordinator holding the current consolidation lease may update the global selection. Resolve the selected repository and remote delivery branch against the live sole eligible PR, its base and both Git refs. Check local ancestry, the saved source and all pending work first. The checkout name does not identify a PR. Preserve every pin of a running job. A stale target blocks new work, not evidence capture for the sealed job.

```powershell
& $python -I -B $hub target validate --repo $repository --workspace $controller --campaign-root $evidence --branch $remoteBranch
& $python -I -B $hub target set --repo $repository --workspace $controller --campaign-root $evidence --branch $remoteBranch --reconciled-head $verifiedRemoteHead
& $python -I -B $hub target recover --campaign-root $evidence --reconciled-head $verifiedRemoteHead
```

Use `set` only after authorized reconciliation, and `recover` only for an interrupted transition. They never create a branch, switch checkouts or promote a commit. After a merge, reconcile private work and any existing successor before creating a sole successor under explicit authority. If persistence fails, retain the PR and retry the recorded transition. Never create a replacement PR for an environment failure.

Windows defaults are Machine-scope `NULLPRIORITY_REPO`, `NULLPRIORITY_WORKSPACE`, `NULLPRIORITY_ACTIVE_BRANCH` and `NULLPRIORITY_CAMPAIGN_ROOT`. The controller writes `NULLPRIORITY_TARGET_REVISION` last after tuple readback. The same phase ledger records prior values, pending selection, revision, PR and commit identities. Readers reject mismatched, uncommitted or partial state. The program reports conflicting User and process names without adopting or deleting them. A running app cannot inherit a subsequent environment change. Pass `active_target.launch_env(snapshot)` after live validation to new children. CI must use the event checkout and ignore local routing. Lack of Machine permission requires a permitted operator to recover, never a silent User fallback.

If the first Machine write was denied and the same PR advanced, run the normal
`recover` command with the newly reconciled remote head. The writer requires
all five Machine values still absent, no committed selection, unchanged routing
and base, verified Git ancestry and a matching later hub commit and tree in
the journal. A fresh pending revision names the superseded intent. Both records
remain in the ledger. Retry an interrupted write against this new revision.
Partial writes on the old head, changed identities and missing evidence require
separate reconciliation. Only a successful Machine readback and matching commit
permit new dispatch.

After a normal reviewed push, verify the remote and local commit and tree.
Run `target advance --reconciled-head SHA` from the held checkout as the
ordinary controller. This appends a source checkpoint for the same committed
Machine selection. It requires a later hub submission, matching tree, forward
ancestry and unchanged routing, PR, base and revision. It cannot initialize
Machine settings, finish a pending update or change the selected branch.
Revalidate without overrides and replan against the new head. Previous
snapshots remain stale even though the selection revision is unchanged.

## Resolve policy, then plan

Supply two strict JSON documents to the compatibility resolver. Carry the resolved factory author and checkpoint settings explicitly. The separate controller context comes from actual user authority, observed controls and available resources after support and independent review are reserved. Do not take it from a worker. An example author request is

```json
{"schema_version":1,"identity":{"campaign_id":"spring","run_id":"day-1","role":"bounded_author","assignment_id":"a1"},"profile":{"profile_id":"openai-codex"},"campaign":{"author_cap":10,"owner_lookahead_ids":30},"run":{"initial_authors":10,"proven_batch_target":10,"proven_batch_max":10,"idle_coalesce_max_seconds":600,"ready_age_soft_limit_seconds":900,"completion_reserve_seconds":1800,"deadline_utc":null,"max_uncached_input_tokens":null,"max_output_tokens":null},"assignment":{"runtime":{"effort":"high"}}}
```

This example permits ten authors at the 16-child starting allocation after six support reservations. One author is already active. Substitute current limits, observations and inventory. Resolve again after growth or rebalancing and retain existing seals. The compatibility resolver's fallback counts do not set factory staffing.

```json
{"authority":{"author_cap":10},"capacity":{"author_cap":10,"active_authors":1,"max_heavy_producers":1},"capabilities":{"profile":"openai-codex","models":{"gpt-6.3-astra":{"efforts":["medium","high"]}}}}
```

Use current provider inventory in place of example values. `runtime` and `roles` may specify an available model ID, effort or explicitly observed tier. The selected profile translates aliases. Resolution records each source in the order defaults, profile, campaign, run, role and assignment. An all-role change replaces older role preferences at that layer. Explicit constraints, existing seals and actual host capacity take precedence. Reuse the immutable effective snapshot until a real input changes. Scheduler-only preferences such as reporting intervals do not enter generation inputs. No preference can grant publication, replace a signed reviewer or remove a gate.

The pure `plan_next(snapshot, effective_policy, now)` accepts a UTC instant and JSON observations. Provide a full local source SHA, qualified `cards`, whole `handoffs`, proven routes, held and accepted IDs, and comparable timings. A card supplies `oracle_id`, owner, route, priority and exact `write_paths`. Include prerequisites, release order, fixtures, generated owners and shared registry intents when relevant. Keep one representative canary on a new route and preserve every existing seal in its entirety. A 30-card portfolio can lead to several 5–10-card handoffs and one epoch. The original operations, tests and review requirements remain attached to each ID.

`plan` is a preview. `record-plan` takes the same arguments and persists input hashes, effective snapshot and decisions under the live hold in the existing ledger and artifact store. It resumes by campaign, run and role identity. New actions have stable keys. A repeat observation produces no duplicate work. Revalidate the current proposal before applying a handoff with `packet`, integrating or freezing. A packet request supplies the decision reference, action key, contract with owner, assigned IDs and claims, complete cards and evidence references. The packet budget applies to optional findings. Never truncate required faces, rulings, material clauses, cases or whole-cohort reviewer coverage.

## Diagnostics and recovery

Use `status` with the returned cursor in `--cursor` and a fresh controller view in `--snapshot`. It verifies the byte prefix, reports meaningful deltas and distinguishes unknown evidence. The hub can request `trace` on exact original commits, integration mappings and their base and target. Batched Git facts still require all ownership, unique mapping and exceptional shared composition checks. A trace is not an approval.

Estimate service time using comparable observed executions and overlapping stages. Follow [factory admission](../../null-priority-card-factory/references/roles.md#coordinator) and apply separate queue watermarks. The legacy planner's incremental ramp applies only to compatibility planning. Observe a healthy producer. Restore validated artifacts or schedule only missing keys in dependency order. Reassess at the age limit and keep a named expiry on any wait. A forecast cold epoch or active hosted run is a reason to combine compatible arrivals, never to mutate a frozen candidate.

For generation, use the canonical manifest and owner store. After a commit changing only the tracked harvest ledger, `scripts/finalize_generated.py --write --resume-from harvest-outcome-history --db <pinned-db>` can validate unchanged parent payloads for the current source. Missing or inconsistent optional evidence retains the normal fallback. Strict `--assemble` never repairs receipts. Authenticate the durable main bundle, update and fully check history, refresh the scheduler and check required postconditions. Warm-cache and tracked-only results cannot substitute for finalization or acceptance.

Bind the entire selected case union to the reservation. Use measured module duration and setup cost with `hub_jobs.partition`. Reserve different pinned and compact jobs. A retry includes the previous failed execution ID and a reason. Failed, incomplete, unexpected, missing and skipped cases retain their true status. Report usage only for observed windows, with cached input separated from uncached input and total output including reasoning.

Use `qualify` with the hub's real pinned plan, assignment, dispatch, submissions and observations references and artifact root. Codex uses its original Desktop rollout. The [Antigravity adapter](providers/gemini.md) requires its own observed child and a supported native channel. An adapter or a parsed example alone cannot qualify a host. New certification requires explicit authority, fresh seals and a qualified native observer with a matching completed invocation. Never require a second provider to certify the same cohort.

Read timing sidecars under `local/generated-owner-timing/` by execution ID. Match `validation_ids` to the actual owner envelopes. History refresh has an independent total. Missing termination is unknown. Failure, deferral and interruption never imply success. Timings are diagnostic and do not change cache identity, validation or receipt authority.

For mixed operation and review, provide separate `capabilities.operation` and `capabilities.certifier` inventories in the trusted context. Use the [native setup](providers/gemini.md) only when selecting that lane. The operation's requested controls cannot replace the reviewer contract. A proposal must still validate both lanes when it is applied.

## Applying a decision

A preview, a requested model or a governor sample alone grants no authority. The existing trusted hub supplies a separate context to `record-plan` with `control = {controller_id, wave, assignment_ref}`. The anchor must match the controller, run, raw assignment and contract, seal, hub ledger entry and artifact hashes. Retain the existing writer boundary. The governor must be green. Supply active author and heavy producer limits, a current observation ID, affirmative review, native and stable-input availability, positive review and verification capacities and actual provider inventory for the selected role and independent reviewer. Mark demand explicitly with classification, eligibility and source qualification. Never reuse stale snapshots.

Author and mapper roles can request scoped handoffs. Mapper packets carry the mapping role. Use the hub role for integration, owner, assembly and publication-review proposals. The trusted bridge applies an action with `hub_control.apply_action(target, reference, key, expected_kind, source=sha, controller_id=controller_id, operation=callback)`. The callback receives the exact approved action and validated child environment, enforces the step's remaining existing gates, and returns a nonempty JSON receipt. A callback is code supplied by the trusted controller, never a command from a packet. Unchanged input returns no new actions. Its pending keys remain usable under the current decision until acknowledged. Remeasure capacity with a new observation ID before the progress interval expires.

Before launching a new focused job, supply the content-addressed `verification_dispatch` in the frozen snapshot, including the target revision, sealed plan digest, independent reviewer, candidate and complete disjoint job selection. Call `hub_evidence.launch` with target, decision reference, key and controller ID. Each job sets `env.MTG_CARD_DB` to the absolute selected database. The hub sets the pinned override only for pinned jobs and clears inherited overrides. `runtime.inputs` carries the interpreter's cache tag as `abi` and four objects named `python`, `catalog`, `native` and `native_receipt`, each with absolute path and SHA-256. Require the existing verified build receipt for the exact Rust inputs. The launcher checks those file identities before launch, in the child and on completion. These checks do not independently prove the receipt's build provenance.

For an explicitly authorized continuation of an already sealed wave while Machine initialization is deferred, call `active_target.resolve_held(overrides)` with all four fields explicitly. This separate mode requires the current held controller, live sole PR, matching branch, head and base, and all five Machine values absent. A pending transition can veto selection. It cannot supply authority, values or a committed revision. After a normal push in the same hold, verify the live remote, local ancestry and corresponding hub submission before resolving a fresh held snapshot. Old snapshots stay invalid. There is no fallback on failed validation. `hub_control.apply_legacy(target, wave=wave, assignment_ref=seal['assignment'], controller_id=controller_id, source=sha, work_id=logical_step, operation=callback)` verifies preexisting ledger evidence, original artifacts and base ancestry. The callback receives the original assignment and a scoped environment without a revision marker. Do not use this mode for new dispatches, new assignments, or changing global settings.

Never launch a second copy on ambiguous process loss. `reconcile_interruption` requires a separate pinned observation and trusted verifier establishing completed or never-started status. A failed process or missing completion report requires a new execution ID, the terminal predecessor and a reason. Evidence capture for existing jobs does not require a new target. Never run a second lock-taking publisher within the lease. Return an authorization receipt, revalidate immediately, and let the external controller independently check the exact reviewed SHA and live target under its own lock.
