# Running an overnight shift

Use the [operator commands](operator.md) from the held controller. A saved plan, a sleeping thread and an operating-system scheduler cannot invoke native children. Keep the authorized coordinator present to call the tools. If it cannot observe or start a turn, retain claims and record the limitation. Never manufacture a receipt or estimate acceptance from the number of open threads.

## Before starting the clock

On resume, preserve both original clocks. On a fresh run, record setup separately and start the card clock at the first observed author start. Resolve a single effective team policy, current target, machine revision, controller identity, ledger prefix, current claims and native inventory. Reconcile dirty work, inherited failures, pending approvals, unresolved workers, reservations, frozen sources and any existing generation process. Keep a previous failure visible after a successful repair. Do not repeat completed setup because a new coordinator started.

**Prepare a runnable queue while the current shift is still producing.** Each scout should map a different demand family. Rank incomplete saved/imported deck demand, then newest Commander releases, then permitted legal gaps. Give prerequisites their inherited priority. Identify high-yield consumers of already proven owners alongside difficult canaries. Record the complete clauses, selectors, shared owner and permission to pass any blocked higher-ranked work. A list of names or an unbound contract is not ready supply.

Have scouts share one [source map](../../null-priority-card-family-consolidation/references/ownership.md) per implementation route. Include the base, worktree commit, local changes, concrete callers, selectors and remaining unknowns. Authors reuse this evidence and verify only changed paths. Use direct local tools for routine analysis. Start specialist tools only for a task that needs them and release them when that task ends.

Prepare one replacement for every two occupied author lanes. Use measured scouting latency and likely completions to raise this buffer if supply runs dry. Prepare clean source-pinned worker checkouts and verify Python, native and catalog readiness before requesting a start where possible. Do not reserve future write paths for speculative work. Serialize Git mutations, then run independent read-only checks outside the transaction. A valid ready receipt applies only to its original checkout and inputs.

## Reuse the local environment

Prepare the interpreter while the preceding checkpoint is under test. Make one
worktree-local CPython 3.12 environment per owner. Use the machine's shared
package cache with an immutable version manifest from a qualified checkout.
Verify interpreter identity, dependency files, version pins and binary ABI
before installing into a clean environment. When the wheels are already cached,
the following PowerShell command installs independent copies without a build.

~~~powershell
$py = '.\.venv\Scripts\python.exe'
uv pip install --offline --no-build --link-mode copy --python $py -r requirements.txt -r requirements-dev.txt -c $pins
uv pip check --python $py
~~~

Supply an absolute path to the reviewed constraints file in `$pins`. If the
cache misses, provision the missing pinned wheel once and repeat the check.
Compare installed versions with that manifest and import the packages in
isolated mode. Check each module path against the worker's own site-packages.
Exercise the actual server import path before handing a selector suite to a
tester. A passing worktree bootstrap can still leave server imports unavailable.

Pair a worktree with a native receipt only after checking every declared Rust
source and build input. Preserve the previous binary outside the checkout.
Verify the copied binary's checksum, ABI and smoke result under the receiving
interpreter. Route changed Rust inputs to a single builder and keep unrelated
Python development moving. Record build, install and test durations separately.

### Reuse a build on the same machine

When only non-native inputs changed, compare the complete set of native source
paths and byte hashes with the verified build receipt. Include Cargo manifests,
locks, build scripts, toolchain, target, flags, interpreter and ABI. Recheck the
binary digest and run the normal import and smoke checks in the receiving
checkout. Issue a new consumer receipt bound to its commit, tree and original
build receipt. Rebuild on any mismatch or incomplete proof. Keep prior test
results attached to their original sources.

### Freeze the gate before staging

Before any writer stages a gate, preserve the reviewed template bytes in a
private file named by SHA-256. Verify the copy and bind every reader to that
file. Record the rendered gate and configuration hashes separately. Check
the expected inputs before launch and at exit. Treat drift as an invalid run.

Try a changed runner in a separate directory with the same frozen inputs.
Compare selector IDs, ordered subcases, failures and provenance with the
current runner. On disagreement, keep both records and use the last verified
runner. If a live gate needs restoration, the authorized writer must verify the
lease, drain consumers and match the installed bytes before restoring the
saved original. Stop on unknown bytes or ownership.

### Verify the actual producer

Read each changed Python file as bytes and compile it before handoff. Require
the existing class and method names to survive unless a reviewed one-to-one
mapping preserves every obligation. Compare discovered IDs to both the sealed
checklist and all prior evidence declarations. Check helpers against the
test framework's own instance attributes. A method called `_outcome`, for
example, collides with `unittest.TestCase` state.

Before an expensive run, collect the exact parameter identities with the
producer's serializer. Give every subcase a unique, stable JSON label. Include
the distinguishing seat, action or option so two different cases never share
one token. Keep the real value in the operation under test, including malformed
payloads. A passing unlabelled suite cannot establish a complete case receipt.

Verify both environments through the same CPython, native library and catalog
reader that will run the tests.

* For a pinned job, check the absolute database path and byte hash against
  the independently sealed baseline. Compare the SQLite metadata for the
  Oracle source, Oracle projection and rulings with that baseline. Pass the
  database path as `MTG_CARD_DB` and `QUORUNE_PINNED_CARD_DB`, plus the verified
  **Oracle source** digest as `QUORUNE_PINNED_ORACLE_SHA256`.
* For a compact job, set `MTG_CARD_DB` to the sealed compact catalog and remove
  both pinned variables. Verify the effective child environment before running
  a test that creates a temporary database. Keep the parent's settings intact.
* Exercise collection, process completion, typed failures and reconciliation
  in the controller's isolated environment. Validate the exact terminal schema.
  A successful terminal has the execution ID, work digest and zero exit code.
  The producer adds `incomplete` only for an incomplete result.

On a setup failure, distinguish an unchanged retry from a material change.
Retain failed work and the original dispatch. A changed environment needs a
new candidate input map, complete paired jobs and independent review. Keep
each receipt attached to its original dispatch.

## Stay on the dispatch path

1. Reconcile pending requests against native observations. Finish durable handoffs, issue exact tester receipts and resolve current holds. Verify actual writes, the exact submission, unresolved writes and the acknowledgement before allowing reuse.
2. Run `tick` before broader analysis. Give the first qualified portfolio to an author immediately. Continue compatible work on the same thread if context and authority permit. Rotate to a fresh thread for an independent route. Scan past conflicts, held IDs, missing prerequisites and saturated queues. Assign the shared change once.
3. Invoke native actions immediately. Record admission and actual start separately. Check `dispatch.missed_starts`, `remaining_portfolios` and `next_poll_seconds` before waiting. Cap any wait by the earliest pending deadline. If preparation consumed the refill budget, preflight the next checkout earlier. Never retry an ambiguous launch. Rejections need an original native refusal, verified release and a fresh approval.
4. Aim for 30 compatible whole cards per proven portfolio, released as predeclared 5–10-card checkpoints. A new mechanism gets one complete canary, negative controls, dependency checks and repairs. Return a short completed turn to productive work immediately. Reassess after 20–45 useful minutes without requiring anyone to wait out a timer.
5. Delegate monitoring. Keep one successor writer, one shared native builder, one shared generation producer and an independent exact-Medium Astra certifier. Test immutable commits while authors continue. Release process reservations on actual exit. Recheck all changed inputs before freezing. A healthy hosted run may outlast the soft publication interval.

### When seats are empty

| Observation | Immediate action |
| --- | --- |
| Ready independent work and an empty author slot | Dispatch before writing another report. Recheck a missed native event before retry. |
| Many proposals, few qualified packets | Have scouts finish missing diagnostics, owner boundaries and exact selectors. Count launchable packets separately. |
| One family needs shared code | Queue a named owner, record dependent IDs, and admit other eligible families. Requalify dependents after proof. |
| Busy tests or registry work | Prioritize affected repairs and drain the affected queue. Continue other routes while their forecasts fit. |
| Few test or scout tasks | Lend only idle support capacity at a safe boundary. Restore it at the high watermark. Never lend the certifier or a reserved process. |
| Host pressure | Inspect governor reasons. Stop heavy starts first. Preserve in-flight work and schedule a bounded recheck. |
| No corroborated native start | Retain claims, reconcile the original rollout and record the uncertainty. A queued message is insufficient. |

## Calibrate capacity

Measure incremental memory for a real author including shell, local searches and any task-specific helpers. Use a conservative allowance for peak costs. Avoid summing shared pages across processes as though each were private. If cost is unknown omit `resources.model_gib`. The conservative existing governor then applies.

With an explicit measured overhead, two good samples can admit bounded model-only work while at least 6 GiB remains **after** baseline reserves and all projected starts. This grade cannot authorize heavy work, support starts, freezing or publishing. Legacy and heavy work keep the 8 GiB threshold. Below 5 GiB the hard stop still applies. CPU, disk, queue, quota, hold and native limits remain in force. Do not alter the machine, close user processes or change a reservation to force a green sample.

The starting 16 roles and expansion toward 20 are conditional on qualified supply, first-pass results and service capacity. Record occupied roles by actual observation. Do not use lifetime launch counts, review questions or thread availability to claim author throughput.

### Trial batch sizes at the point of admission

Release each qualified pair as it becomes ready. In the first comparison,
eight author starts in groups of four took a median 66 seconds from approval.
Five exceeded one minute. Across the following eight starts in pairs the
median was 45 seconds and all eight started within a minute. These small groups
differed in prompt size and mechanic. Use this as a starting interval and
repeat the comparison against the full acceptance clock.

Measure the age of the verification queue before admitting another cohort.
Preflight first and focus repairs on failed cases and affected controls.
While one candidate is frozen, keep the next owner patches in an isolated
checkout. When the queue is full, assign spare capacity to unresolved
dependencies, realistic negative controls, test timing and independent
inspection. Preserve a clean exact candidate for final review.

Before overlap, sample available physical memory and commit headroom, CPU,
disk and actual slot holders. Reserve the combined memory and one slot per
test process. Each catalog needs a separate interpreter, verified database,
process log and terminal. Serialize any writer to a shared fixture. Compare
time from first reservation through the last receipt, including all retries
and review. A faster start or a higher process count alone earns no credit.

### Schedule full gates by measured module time

Use one authenticated parent job per catalog. On a host with enough memory,
give each parent three worker slots using the existing focused pool. Run all
catalog-local gates in their own process first. Then use the previous receipt's
method times and fixture setup costs to divide eligible test modules among
three interpreters. Keep each module together. Both parents may run concurrently
when their catalogs and mutable fixtures are isolated. Keep globally shared
writers exclusive. If the scope is uncertain, serialize it.

The first eight-card comparison on a 12-core Windows host had full paired
receipts in 431 seconds with six test workers. The previous pair took 978 seconds
with one worker per catalog. The second candidate included an additional
replacement-order test. This measures test time only. Repeat the comparison on
another cohort and keep the full session clock running throughout.

1. Freeze the configuration and the source of the timings before dispatch.
   Check that the union of all child selectors equals the complete required
   roster with no duplicates. Keep each selector's exact parameter tokens.
2. Reserve every worker slot and include the two supervising processes in the
   memory estimate. Check physical and commit headroom, CPU and other active
   reservations twice before launch. Release unused reservations promptly.
3. Compare the command, parent and child execution IDs, exit status, source
   before and after, logs, subcase counts and timing files. Reconstruct the
   full selector and case union from the children. A failed child stops the
   cohort. Preserve all records for diagnosis.
4. Apply the independent review to the entire integrated revision. When an
   uncovered legal action fails, withdraw the affected credit and withhold the
   cohort. Preserve the failure, add a named regression and re-run both gates
   on the repaired commit.

Do not let sorted JSON key order schedule a lane. Specify the order explicitly.
Run the previously failing diagnostic, then the affected cases, smoke, full
compact and pinned cases, and the remaining regressions. Include setup
failures and every method that never started in the next focused run.

Before committing a new test module, update its primary entry in
`platform/test-shards.json`. Run the repository's `validate_partition`
against the candidate tests directory and check for missing, duplicate and
unknown entries. Repeat the normal worktree readiness check before allocating
more workers. A focused pass can succeed while the next checkout fails
discovery.

## Measure complete delivery

Before implementation, freeze the canonical ID, baseline status, source and
rulings, material behavior weights and the independent selectors for each
requirement. Use equal weights for distinct obligations unless the experiment
declares a different basis in advance. A synthetic production-closure label
has no weight. Keep all of its production gates mandatory. A second test
for one requirement adds coverage without changing its weight.

Credit only verified passing behaviors with complete parameter coverage in
both catalogs on the integrated source. An unresolved dependency, skip or
changed input with no applicable evidence earns no credit. Use the lower of
0.9 and the fraction of verified weight. Reserve 1 for full acceptance after
independent review. Preserve failures and subtract lost points immediately.
Invalidate affected consumers together before crediting a shared repair.

Report net new approved unique IDs and net completion-equivalents separately
over the past hour and from the session start, including setup and downtime.
Break out inherited work, previously trusted repairs, publication and hosted
acceptance. Keep the earlier author-only clock as a diagnostic. Measure cached
input, uncached input, output and runtime by role. With zero accepted IDs the
per-card token cost is undefined. Keep waits distinct from signed progress.
Compare matched families over repeated cohorts and keep a change only when
completed throughput improves without increasing unchecked work.

### Capture the first failure

Stream each failure with its source, catalog, method, subcase and traceback.
Send the first reproducible case to its owner while the remaining checks run.
Keep setup failures separate from failed assertions. After a repair, retest
every failed method with its full parameter set and the affected regression
controls on the new source. Check collection and terminal receipts. Retain
both full catalog suites and the independent review.

Compare matched cohorts from the original session start through acceptance.
Record time to the first actionable failure, repair handoff, verified retest
and final decision. Include queueing, setup, duplicate work and invalid runs.
Keep a change only if repeated comparisons improve net accepted IDs per hour
without lost coverage or a growing verification queue.

## Report and stop

For each elapsed hour and the trailing three hours report unique first starts, screens, passes, failures, repairs, unresolved IDs, approvals, trust promotions, publications, full hosted acceptance and losses. Separate inherited carry-in from new work. Show queue ages, missed starts, unobserved time and usable author concurrency. Include setup in the full-session comparison. Compare matched mechanics and complete obligations before resizing.

On a stop request, issue `pause`, verify `status` and cease new intake. Collect existing submissions, preserve signed progress and outstanding tests, and record the exact private commits, uncommitted paths, holds, active jobs, source pins, test failures and next actions. Release only verified clean claims. Stop owned monitors when the agreed work has drained. Do not create a schedule, leave a detached dispatcher, restart on a timer, or automatically publish. An explicit later instruction to resume permits `resume` after live reconciliation.
