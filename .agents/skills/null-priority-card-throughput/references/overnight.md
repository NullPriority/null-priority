# Running an overnight shift

Use the [operator commands](operator.md) from the held controller. A saved plan, a sleeping thread and an operating-system scheduler cannot invoke native children. Keep the authorized coordinator present to call the tools. If it cannot observe or start a turn, retain claims and record the limitation. Never manufacture a receipt or estimate acceptance from the number of open threads.

## Before starting the clock

On resume, preserve both original clocks. On a fresh run, record setup separately and start the card clock at the first observed author start. Resolve a single effective team policy, current target, machine revision, controller identity, ledger prefix, current claims and native inventory. Reconcile dirty work, inherited failures, pending approvals, unresolved workers, reservations, frozen sources and any existing generation process. Keep a previous failure visible after a successful repair. Do not repeat completed setup because a new coordinator started.

**Prepare a runnable queue while the current shift is still producing.** Each scout should map a different demand family. Rank incomplete saved/imported deck demand, then newest Commander releases, then permitted legal gaps. Give prerequisites their inherited priority. Identify high-yield consumers of already proven owners alongside difficult canaries. Record the complete clauses, selectors, shared owner and permission to pass any blocked higher-ranked work. A list of names or an unbound contract is not ready supply.

Have scouts share one [source map](../../null-priority-card-family-consolidation/references/ownership.md) per implementation route. Include the base, worktree commit, local changes, concrete callers, selectors and remaining unknowns. Authors reuse this evidence and verify only changed paths. Use direct local tools for routine analysis. Start specialist tools only for a task that needs them and release them when that task ends.

Prepare two rounds of [ready packets](roles.md#scouts) for 12 implementers. Use measured scouting latency and likely completions to raise this buffer if supply runs dry. Prepare clean source-pinned worker checkouts and verify Python, native and catalog readiness before requesting a start where possible. Do not reserve future write paths for speculative work. Serialize Git mutations, then run independent read-only checks outside the transaction. A valid ready receipt applies only to its original checkout and inputs.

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
4. Dispatch five-card packets on proven routes. New mechanisms need a complete canary, negative controls, dependency checks and repairs. Implementers self-review and write tests. Only the High-effort consolidator runs the required test union, normally at about 30 submitted cards. Refill without waiting for a test batch to fill.
5. Delegate monitoring. Keep one successor writer, one shared native builder, one shared generation producer and an independent certifier matching the sealed route. Test immutable commits while authors continue. Release process reservations on actual exit. Recheck all changed inputs before freezing. A healthy hosted run may outlast the soft publication interval.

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

Keep at least `verification.reserve_gib` from [flow.json](../flow.json) free on both physical memory and commit headroom after pending reservations and projected peaks. The default and minimum are 2 GiB. Increase the setting for a larger safety margin. The governor's `--reserve-gib` covers additional pending costs only. Do not count already observed usage twice.

Require two consecutive healthy samples for each lane. Charge the heavy peak on top of projected starts and preserve separate [verification costs](verification-plan.md). Author-only headroom cannot authorize heavy work, support starts, freezing or publishing. Keep original observations for replay under their recorded restrictions. CPU, disk, queue, quota, hold and native limits remain in force. Do not alter the machine, close user processes or change a reservation to force a green sample.

Team size depends on current authority, qualified supply, first-pass results and service capacity. Record occupied roles by actual observation. Do not use lifetime launch counts, review questions or thread availability to claim author throughput.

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

### Check the final test inputs before reserving workers

Freeze the integration revision after the last shared change. Build one
inventory of its methods, parameters, test file hashes, primary shards,
registration sources, native consumer and catalog receipts. Use it for the
gate, its scheduler and the independent reviewer. Keep historical timing
records separate from current source hashes. Exercise the actual scheduler
on both lanes before opening the exclusive gate window.

One eight-card cohort had four stale scheduler hashes despite a valid
gate manifest. Rebinding the actual held files caught this before launch.
The corrected scheduler reproduced all 1,110 shared methods across 55
modules, 1,541 subcases per catalog and both sets of local controls.
A schedule proves coverage of the plan only.

Count distinct work before adding a cache. On an earlier accepted cohort,
872 clause and gate references pointed to 426 distinct method observations.
Each catalog already executed each required method once. Indexing them
simplified the audit and saved no execution time. Keep every clause link,
including dependencies shared by several cards.

Use the earliest failed behavior, its direct dependents and representative
negative controls for fast development feedback. Run the complete required
roster on the final integrated revision. Run additional staging regressions
when a specific risk, contract or shared change requires them. Record which
question they answer. Never copy a staging result to the final gate. In one
72-minute staging attempt, the two 860-method regression lanes took 56
minutes before final integrated work could begin. Removing redundant
staging work is a trial until the acceptance clock shows a gain.

Predict identifiers derived from serialized game state before the test runs.
A changed registry can alter a node's capability fingerprint, which in turn
changes the semantic hash of the entire face. Independently recompute the
current closure and semantic payload. Restore only the previous authority
fields in a copy and require it to reproduce the old semantic hash. Keep
the case name, material behavior, source, rules, profile and expected
mutations fixed. Preserve the failed observation. Any unexplained change
requires investigation.

### Audit the witness before starting long jobs

Compare each frozen clause with the statements and assertions in its mapped
tests. Check which state changed and which failure path was reached. Two
permanents do not establish a copied trigger. A rejected command that never
mutated the game proves admission checks. For rollback, inject a failure
after the named mutation, assert the fault site was reached on changed
state, verify exact recovery and complete the resumed legal action. For a
redirect, inspect both original and final destinations and the affected
incarnation. For authority, compare the pilot, each affected seat and a
spectator before and after the decision.

Ask an independent reviewer to flag missing behaviors on the immutable
source before expensive verification. Run any additional witnesses in an
isolated, separately pinned package at that same revision on both catalogs.
Keep the original verification plan unchanged. A failed or unsupported
branch stays open. A product or planned test change requires a new candidate.

On the same twelve-core machine, a later direct comparison with 860
common regression methods per catalog took 69m57s for sequential primary
and regression phases, then 26m35s when the two catalogs ran together with
three module workers apiece. All 1,132 common parameter cases remained in
each catalog. Fifteen method bodies changed, and seven methods were added
per catalog. The coordinator took 51m28s through restoration, with 22m17s
before job launch. Record both intervals. Fix repeated setup before adding
more workers. Use a separate dry execution of the actual authorization
arguments, including physical and commit headroom, before reserving a pair.

Run control-changing and copied-trigger witnesses before a long gate.
Exercise a new controller who is also the affected player. Preserve the
original participant for an unconditional triggered choice. Recheck an
intervening condition for the resolving copy's controller. Preserve the
announced distribution when the copy changes controller or targets. Also
test a countered original and malformed saved copy context. Two legal
opposing-copy regressions passed every prior named gate and were caught
by this independent check.

### Measure and reuse setup

For repeated enumeration, try [verified shared discovery](discovery.md). A fresh worker can reuse the result when the parent authenticates
the exact source, parser, runtime, policy and ordered result. Inventory
all candidate files again and compare every byte. Rebuild on any legitimate
source change. Reject a corrupt or inconsistent artifact and preserve it
for diagnosis. Keep the discovery cache and proof of gameplay separate.

In a clean 4,761-module comparison the ordinary call took 23.31 seconds,
publishing a cache took 27.64 seconds, and a new interpreter returned
the same 41,694 ordered test IDs in 1.89 seconds. This is one warm trial.
Repeat on a different revision before turning the optimization on by default.
A same-length edit with a restored timestamp must invalidate the old data.

When an offline package cache disagrees with the distribution's RECORD,
stop before importing the new environment. Check the archive and every
member in a trusted independent interpreter. Rebuild the affected private
environment from verified original wheels. Preserve failed attempts and
leave shared installations alone. Byte-identical copies in other
environments cannot prove correctness. Keep child stderr with each failure.
A startup pilot found 65 modified payloads in eight cached distributions.
Verifying all 37 wheel manifests and each installed file caught this
before any new author could rely on them.

### Reuse prepared rules within one fixture class

Profile the setup and the behavior separately. In one 19-method class
that opened the same pair of decks, preparing the rules per player count
reduced compiler calls from 3,760 to 376 and elapsed time from 177.45 to
47.02 seconds. A reversed, smaller comparison saved 22.1 percent. These
figures apply to one fixture on a pinned catalog.

Use the existing prepared-rules interface only where the fixture
guarantees an identical deck roster, profile, catalog and rule inputs.
Require fresh session state, independent registry copies and real
authorization on every creation. Clear the cache at teardown or when
the catalog version changes. Run the mutation, dependency withdrawal,
game record and replay controls before expanding this optimization.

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
