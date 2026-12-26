# Throughput controller

Use the established Python 3.12 environment at the selected controller checkout. All examples use the same hub. Input and evidence files stay outside Git. The hub has no persistent background process.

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

## Resolve policy, then plan

Supply two strict JSON documents. The request contains preferences. The separate controller context comes from actual user authority, observed controls and available resources after support and independent review are reserved. Do not take it from a worker. An example author request is

```json
{"schema_version":1,"identity":{"campaign_id":"spring","run_id":"day-1","role":"bounded_author","assignment_id":"a1"},"profile":{"profile_id":"openai-codex"},"campaign":{"author_cap":6,"owner_lookahead_ids":40},"run":{"initial_authors":3,"all_roles":{"effort":"high"},"proven_batch_target":10,"proven_batch_max":20,"idle_coalesce_max_seconds":600,"ready_age_soft_limit_seconds":900,"completion_reserve_seconds":1800,"deadline_utc":null,"max_uncached_input_tokens":null,"max_output_tokens":null},"assignment":{"runtime":{"effort":"medium"}}}
```

A small example of controller context is

```json
{"authority":{"author_cap":6},"capacity":{"author_cap":5,"active_authors":1,"max_heavy_producers":1},"capabilities":{"profile":"openai-codex","models":{"gpt-6.2-sol":{"efforts":["medium","high"]}}}}
```

Use current provider inventory in place of example values. `runtime` and `roles` may specify an available model ID, effort or explicitly observed tier. The selected profile translates aliases. Resolution records each source in the order defaults, profile, campaign, run, role and assignment. An all-role change replaces older role preferences at that layer. Explicit constraints, existing seals and actual host capacity take precedence. Reuse the immutable effective snapshot until a real input changes. Scheduler-only preferences such as reporting intervals do not enter generation inputs. No preference can grant publication, replace a signed reviewer or remove a gate.

The pure `plan_next(snapshot, effective_policy, now)` accepts a UTC instant and JSON observations. Provide a full local source SHA, qualified `cards`, whole `handoffs`, proven routes, held and accepted IDs, and comparable timings. A card supplies `oracle_id`, owner, route, priority and exact `write_paths`. Include prerequisites, release order, fixtures, generated owners and shared registry intents when relevant. Keep one representative canary on a new route and preserve every existing seal in its entirety. A portfolio of forty can lead to several ten-card handoffs and one epoch. The original operations, tests and review requirements remain attached to each ID.

`plan` is a preview. `record-plan` takes the same arguments and persists input hashes, effective snapshot and decisions under the live hold in the existing ledger and artifact store. It resumes by campaign, run and role identity. New actions have stable keys. A repeat observation produces no duplicate work. Revalidate the current proposal before applying a handoff with `packet`, integrating or freezing. A packet request supplies the decision reference, action key, contract with owner, assigned IDs and claims, complete cards and evidence references. The packet budget applies to optional findings. Never truncate required faces, rulings, material clauses, cases or whole-cohort reviewer coverage.

## Diagnostics and recovery

Use `status` with the returned cursor in `--cursor` and a fresh controller view in `--snapshot`. It verifies the byte prefix, reports meaningful deltas and distinguishes unknown evidence. The hub can request `trace` on exact original commits, integration mappings and their base and target. Batched Git facts still require all ownership, unique mapping and exceptional shared composition checks. A trace is not an approval.

Estimate service time using comparable observed executions and overlapping stages. Admit one more author only after proof, stable inputs and drain. High and low backlog watermarks default to one and half a cycle. Observe a healthy producer. Restore validated artifacts or schedule only missing keys in dependency order. Reassess at the age limit and keep a named expiry on any wait. A forecast cold epoch or active hosted run is a reason to combine compatible arrivals, never to mutate a frozen candidate.

For generation, use the canonical manifest and owner store. After a commit changing only the tracked harvest ledger, `scripts/finalize_generated.py --write --resume-from harvest-outcome-history --db <pinned-db>` can validate unchanged parent payloads for the current source. Missing or inconsistent optional evidence retains the normal fallback. Strict `--assemble` never repairs receipts. Authenticate the durable main bundle, update and fully check history, refresh the scheduler and check required postconditions. Warm-cache and tracked-only results cannot substitute for finalization or acceptance.

Bind the entire selected case union to the reservation. Use measured module duration and setup cost with `hub_jobs.partition`. Reserve different pinned and compact jobs. A retry includes the previous failed execution ID and a reason. Failed, incomplete, unexpected, missing and skipped cases retain their true status. Report usage only for observed windows, with cached input separated from uncached input and total output including reasoning.

Use `qualify` with the hub's real pinned plan, assignment, dispatch, submissions and observations references and artifact root. Only the native Codex observation parser is qualified here. Other host profiles can express supported work and preserve historical contracts. New certification requires explicit authority, fresh seals and a qualified native observer with a matching completed invocation. Never require a second provider to certify the same cohort.
