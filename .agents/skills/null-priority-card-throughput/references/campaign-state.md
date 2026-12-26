# Campaign state and structural reconciliation

Coordinator and hub load this reference. [Acceptance](acceptance.md) owns semantic verdicts, [wave planning](wave-planning.md) owns batching, and the selected provider reference owns routes. The [schema-2 guard](../scripts/campaign_guard.py) is a read-only reconciler, not a launcher, gameplay classifier, live Git inspector or proof of authentic execution.

## Durable campaign, immutable waves

Keep one private campaign directory outside Git and disposable worktrees. Preserve the original queue, full source/ruling/expected-behavior records, wave assignments, file claims, patch/attempt ledger, candidate manifests, raw process results, review notes and append-only state events. One hub writes integration and authoritative state. Workers submit outcomes and cannot prune the queue or award acceptance.

The outer campaign persists across branches explicitly selected for delivery, provider handoffs and successive waves. Each guard `run_id` identifies one stable wave roster; `cohort_id` identifies one frozen verification attempt within it. On resume, reconcile actual source/input identities, live processes, leases, submissions and pending/blocked IDs. Transfer the single writer lease explicitly after stopping the prior writer's mutations. Changing provider does not reset failures or make old evidence current.

Before dispatch, independently seal the full wave assignment and its digest. After integration, seal a verification plan that repeats every card unchanged, links the assignment digest and explicitly selects whole ownership batches. Full source/clauses/rulings are independently derived before worker dispatch. Preserve predecessor, reason and authorization for any roster amendment in the outer ledger; never overwrite history or count removed scope as implementation. The guard cannot discover a card or obligation omitted before trusted sealing.

## Schema 2

JSON schema values must be integer `2`, not boolean `true`. Oracle IDs are canonical UUIDs; duplicate JSON keys and list identities reject. V1 receipts remain historical. Reconstruct new records from original evidence; changing a schema number does not migrate evidence.

| Record | Required fields |
| --- | --- |
| Assignment | `schema`, `run_id`, `controller_id`, full `cards`, `batches`, `shared_jobs` |
| Each card | Exactly `oracle_id`, `worker_id`, `source_sha256`, `binding_kind`, `material_clauses`, `required_tests` |
| Each batch | Exactly `batch_id`, `worker_id`, `oracle_ids`, `write_paths` |
| Each job requirement | Exactly `job_id`, `required_selectors` |
| Verification plan | `schema`, `run_id`, `controller_id`, `cohort_id`, `assignment_sha256`, `candidate`, unchanged full `cards`, `author_ids`, `reviewer_route`, `included_ids`, `selected_attempts`, `jobs`; optional diagnostic `historical_accepted_ids` |
| Candidate/current target | Exactly `commit`, `tree`, `inputs_sha256`, `diff_sha256`, `profile` |
| Submission snapshot | `schema`, `run_id`, `assignment_sha256`, `current_attempts`, per-ID `cards` dispositions |
| Controller observations | Matching schema/run/controller/candidate/cohort, `plan_sha256`, and artifact references `tests`, `review`, `runtime` |
| Artifact reference | Exactly relative `path` and `sha256`; nonempty matching file inside the evidence directory |

Git commit/tree identities are forty lowercase hex characters; SHA-256 identities are sixty-four. Profile is `commander_review`. Input closure includes catalog/rulings, compiler/rules, registry/evidence, native build, fixtures and relevant configuration. Planned binding kinds are `generated`, `native` and `vanilla`. Generated cards need material clauses; every card needs concrete witness selectors.

Batches partition the entire wave without duplicate IDs and agree with assigned workers. Exact repository-relative POSIX file claims reject overlaps, ancestor claims, backslashes, wildcards, path traversal, noncanonical separators, control characters and trailing-dot/space components. Comparisons are case-insensitive. An empty `write_paths` list is valid when the worker has no repository writes and returns structured intent for hub-owned edits; it never waives behavioral evidence. Reads may overlap and stay pinned. Hub registry/generator writes have separate ownership outside worker claims. Real file type, symlinks, platform aliases and submitted-path coverage require actual repository preflight; string validation cannot establish them.

`included_ids` is a nonempty union of complete batches. `selected_attempts` maps exactly those batch IDs to current attempt IDs. Every plan retains the entire original wave's cards, including excluded pending or blocked work. Twelve roughly thirty-card batches are a planning default; the guard supports other sizes without changing the evidence contract.

Assignment `shared_jobs` and plan `jobs` are nonempty. Assignment shared jobs are the checks truly required for every cohort; family-specific and final-wave obligations belong in the appropriate sealed plan after impact analysis, not in every cohort merely because their cards are mapped ahead. Each shared job remains under its logical ID with all sealed selectors. Plan jobs also cover every included card's required selectors and all additional obligations from authoritative impact policy. Distinguish configuration/lane obligations through logical job identity; the same selector under two required configurations cannot be deduplicated into one obligation.

## Current attempts and candidate scope

The hub derives `current_attempts` and one row per ID from the append-only submission ledger. Each row identifies `oracle_id`, assigned `worker_id`, `attempt_id`, `status`, and a reason for non-success. Statuses are `submitted`, `pending`, `blocked`, `failed`, `deferred`, `skipped`, `interrupted`; `accepted` is forbidden. Keep prior attempts in history instead of mixing duplicates into this snapshot. Selected attempts must equal the authoritative current attempt for every included batch.

Missing rows remain pending. Excluded submitted rows await inclusion; ordinary excluded blocked/failed dispositions stay visible without vetoing an otherwise valid included cohort. Foreign, malformed, duplicate or inconsistent rows prevent all acceptance. Snapshot completeness is the trusted controller's responsibility; an old success cannot override a new failed attempt.

The integrated candidate contains selected included changes, authorized hub changes and the established base. Do not leave an unaccepted excluded batch's changes in A+B source and label the same tree an A-only repair. Reconstruct the candidate, compare actual paths/patch identities, recompute impact and obtain independent full-diff review. The guard does not inspect the Git diff to do this for the hub.

## Observed jobs, clauses and review

Observations, aggregate tests, review and runtime each match the run/controller/candidate, `cohort_id` and exact `plan_sha256`. A changed plan requires newly bound evidence even if its commit did not move.

Tests contain `jobs` and exactly the included `cards`. Observed logical job IDs equal the sealed jobs with no duplicates. Every job has distinct `execution_id`, actual argv `command`, `finished: true`, integer `exit_code: 0`, exact `observed_before` and `observed_after`, `requested_selectors`, nonempty actual `collected`, exact `outcomes`, and preserved `log` and `raw_report` artifacts. Requested selectors equal the sealed requirements. All required selectors must be collected and passed; required skips, xfail/xpass or missing witnesses cannot pass. Any additional failed/error collected result rejects the candidate even with exit zero.

The deterministic normalizer handles framework collection expansion, parameter cases, subtests, profiles, process timing and raw report interpretation. Unknown/truncated/contradictory reports fail closed. Each required configuration is a distinct obligation. The controller gives every real execution/retry a unique identity across the ledger, not merely within one aggregate.

Each tested card has its exact source digest, complete clause-to-owner/source/expected-result/witness map, binding kind/count/explanation and six gate records: `source`, `clauses`, `binding`, `readiness`, `behavior`, `decks`. Nonempty `job_ids` reference jobs covering its selectors; each gate identifies one of those jobs and a real report with a passed outcome. Shared reports may serve multiple cards. Generated binding needs a positive count. Native/vanilla zero bindings require affirmative production proof. An empty affected-deck set is a checked result. Structural links and opaque hashes do not prove semantic correctness or reachability.

Review covers the complete integrated diff, relevant source, every included card's full clauses and shared-owner effects. It identifies the candidate, reviewer, exact `full_diff_sha256`, `accept` verdict, per-card clause IDs, full note and nonempty invocation ID. All assigned workers, source/integration authors and the controller are excluded from independent review.

Seal the actual reviewer route and require exact runtime agreement:

| Provider | Required normalized route |
| --- | --- |
| OpenAI | `provider: openai`, `model_id: gpt-6.3-astra`, `effort: medium` |
| Gemini | `provider: gemini`, `model_id: gemini-helium`, `effort: high` |
| Claude | `provider: claude`, `family: opus`, resolved actual `model_id`, actual supported/effective `effort` |

Claude bare aliases are not resolved model IDs. Use `runtime_default` only when the actual host/model has no supported effort override, preserving that limitation. The trusted adapter proves family resolution, availability and effective settings from real metadata; arbitrary matching labels cannot do so. Runtime agent and invocation must match that exact review and include hashed `raw_observation` for every provider. Prompts do not change running settings.

## Invocation and atomic accounting

The executable `Fixture` in [test_campaign_guard.py](../scripts/test_campaign_guard.py) supplies complete synthetic examples, including 12-by-30 waves. Independently pin inputs before invoking the CLI; hashing worker-authored success JSON does not establish trusted provenance.

```bash
python .agents/skills/null-priority-card-throughput/scripts/campaign_guard.py \
  --assignment /private/wave/assignment.json --assignment-sha256 "$assignment_digest" \
  --plan /private/wave/cohort-plan.json --plan-sha256 "$plan_digest" \
  --submissions /private/wave/current-submissions.json \
  --observations /private/wave/observations.json --observations-sha256 "$observations_digest" \
  --evidence-root /private/wave \
  --current-target /private/wave/current-target.json --current-target-sha256 "$target_digest"
```

The direct `reconcile` API also requires independently verified `plan_sha256`, assignment and assignment digest. Any global error or nonpassing included card withholds all acceptance for that candidate. Successful siblings become pending with a cohort-withheld reason, not falsely classified as broken gameplay. A new smaller candidate needs new scope and evidence. All original rows remain accounted for:

```text
assigned = accepted + pending + blocked + rejected
```

| Output | Meaning |
| --- | --- |
| `included_ids`, `excluded_ids`, `selected_attempts` | Explicit scope and current revisions |
| `cohort_complete_at_candidate` | Every included card passed declared checks with no global errors |
| `cohort_complete_current_target` | Cohort passed and target exactly matches candidate |
| `accepted_at_candidate` | All included IDs when the whole cohort passed; otherwise empty |
| `accepted_current_target` | Accepted IDs only with exact target equality |
| `complete_at_candidate` | Cohort passed and includes the entire original wave |
| `complete` | Entire wave passed on a present, exactly matching current target |

Exit **0** means full-wave completion on the exact current target. Exit **1** includes successful partial cohorts as well as unfinished/rejected reconciliation: callers must inspect explicit cohort flags, errors, accepted arrays and outstanding rows rather than interpret exit 1 alone as success or universal failure. Exit **2** means invalid trusted inputs/envelopes/seals. A valid 90-card cohort may be promotable while the 360-card wave remains unfinished; no row may be discarded to make exit zero.

Old C receipts remain C history when D is current. No target means no current claim. Final-wave completion requires all IDs at one exact final candidate; unioning historical green lists does not create that proof. There is no automatic dependency-based evidence reuse in this guard. Any repository-authorized reuse needs explicit verified coverage in the external adapter, preserving old execution identity rather than pretending a new job ran.

`accepted_not_in_recorded_history` is diagnostic, not net gain. `net_current_change` stays null until a separate calculation has verified baseline/regression evidence. Count unique IDs once; distinguish confirmed regressions from missing revalidation, and card acceptance from deck readiness, CI, publication and merge.

## Runtime readiness and measurement

**The report bridge is implemented for the supported v3 shard format; automatic production acceptance still requires verified controller integration, semantic mappings and actual host telemetry.** The hub owns launch, snapshots and execution reservations. Preserve raw runtime sources. Unknown job formats remain unsupported, not failed cards or evidence of zero coverage. The guard cannot authenticate the controller, discover omitted obligations or prove behavior from hashes. Shared writable evidence files are not tamper resistance; fixture success does not establish a running campaign.

Record queued, runnable, assigned, actual-start, submitted, integrated, verification-start/end, review-start/end, published, CI-terminal, accepted or invalidated, deck-ready and cleanup events where applicable. Launchers record start before imports and end or exit afterward, including command, candidate, inputs, job identity and cause of retries. Record the exact original endpoint once. [Throughput tuning](throughput-tuning.md#measure-and-act) explains how to derive queue age and rates from these events. Deduplicate shared jobs and usage. Never sum overlapping durations as elapsed time. Include support work and final revalidation. Preserve unknowns.

Preparation runs synthetic infrastructure tests only. Actual implementation and acceptance require the existing semantic gates and classifier controls under the current task's execution authority.

## Hub report bridge

Use [report_adapter.py](../scripts/report_adapter.py) from the trusted controller. Run
`check_commit` for each worker delta against the sealed base, batch and hub paths.
Reserve the writer name `hub`. Reject dirty inputs, symlinks and unclaimed files.
Store each launch in the exclusive ledger before execution. Allocate a fresh execution
ID there, even for retries. Seal the dispatch with the plan envelope, reviewer agent
and turn IDs, jobs keyed by logical ID (exact argv, suite, backend, platform, execution
ID and selectors), and semantic_sha256. The semantic document repeats the envelope
and tested cards with each gate represented by job_id and selector. Derive that mapping
from independent source and gate policy before launching.

After stream drain, call `collect_process` with the monitored process, frozen identities,
start timestamp, raw log/report refs and ordered framework collection. Pin the capture
with the same envelope, selected_attempts, job records, semantic_receipts, review and
runtime refs. For Codex use `observe_codex` on the trusted reviewer rollout. Preserve
the raw records privately. Call `normalize(root, plan_ref, capture_ref, dispatch_ref)`
with independently pinned refs, then reconcile its result with the assignment,
current submissions and current target. Exceptions withhold the entire candidate.
The complete-shard reader supports repository v3 unittest and pytest-xdist reports. The focused producer uses a separate v1 contract.
Keep automatic acceptance disabled for unsupported jobs, unverified semantic mappings,
untrusted evidence stores or missing host telemetry. Never qualify historical receipts
as current by rewriting their envelope.

## Qualify each evidence lane before dispatch

Inventory the actual required jobs, report producer/schema, selectors, platform,
backend and input configuration for the coming wave. The current v3 reader checks
a complete manifest-defined shard. An arbitrary focused selection or CLI gate
needs its own explicitly supported evidence path; do not expand every local check
to a full shard merely to satisfy the adapter, or invent a passing report format.
Preserve the canonical collected IDs at execution alongside the raw report, not
only a count or fingerprint. Reuse existing collection and shard producers.

Qualify the launch-to-reconciliation path with synthetic subprocess and temporary
Git fixtures. Cover an unsupported report, wrong selection, source drift, omitted
IDs, stale attempts, foreign runtime turn, failed/unfinished process, reused
execution identity, plus valid partial-cohort success with the wave still incomplete.
Store the immutable raw rollout or
digest-bound host source reference tied to the worker/reviewer and invocation
alongside the normalized runtime observation. Implement and
verify the selected provider's collector before that lane can authorize acceptance.

Normalize in the frozen candidate's environment. A suite-name cache and imported
test modules from another candidate must not define current collection. A fresh
normalization subprocess is a simple isolation option; share artifacts only through
explicit source/input identity checks. Join phase events and usage by real execution
and invocation IDs, preserving unknown values. A ledger reducer must distinguish
queue wait, actual test work, review, repairs and net accepted IDs from historical
set differences. These integrations extend the existing hub, not a second scheduler.

## Focused hub invocation

Use [hub_evidence.py](../scripts/hub_evidence.py) under the existing single writer
lease. Keep one private evidence root across cohorts. Use snapshot with the reviewed
base SHA and all authoritative input files. Seal command, platform, backend
`focused-unittest`, candidate, logical suite, job and execution IDs, and exact
canonical unittest method IDs. Pin the dispatch before launch. Pass that same
reference to launch and reconcile. Poll the returned process through the existing
monitor and call finish after termination. A failed job retains its execution
directory. Use a new ID on every retry. Verification and normalization use the
frozen worktree's interpreter. Preserve its virtual environment and source until
completion. Keep standalone CLI checks separate and blocked for automatic promotion.
The OpenAI runtime document must include the digest-bound rollout reference.
Other providers require independent qualification.

Append record events to the private phase ledger with run, wave, cohort, batch,
attempt and role. Include execution IDs for jobs and response IDs for usage.
Record queued, assigned, started, submitted, integrated, verification_start,
verification_end, review, accepted, invalidated, repair and cleanup. Pass measured
duration_ns for review, test, import, repair and observed idle intervals only.
Use summarize on one ordered wave with a verified baseline and elapsed wall time.
An absent baseline leaves net gain unknown. Preserve missing observations.

## Prospective policy and evidence

Use the [controller reference](controller.md) for effective snapshots, handoffs, execution reservations, role packets, native collector qualification and target transitions. Preserve every previous plan and its exact contract. A newly requested coordinator or author setting cannot alter an existing review, release an ownership claim or substitute for the observed runtime.
